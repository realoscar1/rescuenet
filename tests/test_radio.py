"""Exercise the physical USB protocol without requiring hardware or pyserial."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'application'))
from lora import SerialRadio, Reassembler, data_frames, TX_GUARD, ACK_TIMEOUT
from core import Node


class Clock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeSerial:
    def __init__(self, zone, bus):
        self.zone = zone
        self.bus = bus
        self.buf = bytearray(f'NODE: {zone}\nSTATUS: READY\n'.encode())
        self.sent = []
        self.closed = False
        self.drop_ack = False
        self.bus[zone] = self

    @property
    def in_waiting(self):
        if self.closed:
            raise OSError('USB disconnected')
        return len(self.buf)

    def read(self, size):
        result = bytes(self.buf[:size])
        del self.buf[:size]
        return result

    def write(self, data):
        frame = data.decode('ascii').strip()
        self.sent.append(frame)
        self.buf.extend(f'TX|RN|{self.zone}|{frame}\n'.encode())
        other = self.bus.get('B' if self.zone == 'A' else 'A')
        if other and not other.closed and not (self.drop_ack and frame.startswith('K|')):
            other.buf.extend(f'RX|RN|{self.zone}|{frame}\nRSSI|-67.5\nSNR|9.25\n'.encode())
        return len(data)

    def close(self):
        self.closed = True


class RadioTests(unittest.TestCase):
    def test_fragmentation_utf8_and_validation(self):
        msg = dict(id='1'*32, body='á'*60, priority='sos', created=123)
        frames = data_frames(msg)
        self.assertEqual(len(frames), 3)
        self.assertTrue(all(len(f.encode()) <= 120 for f in frames))
        r = Reassembler()
        self.assertIsNone(r.feed(frames[2], 'A', 'B', 0))
        self.assertIsNone(r.feed(frames[2], 'A', 'B', 1))
        self.assertIsNone(r.feed(frames[0], 'A', 'B', 2))
        out = r.feed(frames[1], 'A', 'B', 3)['payload']
        self.assertEqual(out['body'], msg['body'])
        self.assertEqual(out['priority'], 'sos')
        self.assertEqual(out['destination'], 'B')
        with self.assertRaises(ValueError):
            r.feed('K|invalid', 'A', 'B', 4)
        with self.assertRaises(ValueError):
            data_frames(dict(msg, body='á'*61))

    def test_usb_ack_cooldown_dedup_and_reconnect(self):
        clock, bus = Clock(), {}
        def make_radio(zone):
            return SerialRadio(zone, '/dev/fake'+zone, clock=clock,
                               serial_factory=lambda *a, **k: FakeSerial(zone, bus))
        with tempfile.TemporaryDirectory() as temp:
            a = Node('A', 'http://127.0.0.1:1', Path(temp)/'a.db', radio=make_radio('A'))
            b = Node('B', 'http://127.0.0.1:1', Path(temp)/'b.db', radio=make_radio('B'))
            def poll():
                a.read_radio(); b.read_radio(); a.read_radio(); b.read_radio()
            def row(node, mid):
                return next(m for m in node.snapshot()['messages'] if m['id']==mid)
            poll()
            self.assertTrue(a.radio_enabled and b.radio_enabled)
            for _ in range(3):
                a.heartbeat(); b.heartbeat()
            self.assertEqual(a.mode, 'LORA')
            self.assertEqual(b.mode, 'LORA')
            body = 'á'*60
            mid = a.submit(body, 'sos')
            a.process_queue()
            self.assertEqual(row(a, mid)['attempts'], 1)
            self.assertEqual(row(a, mid)['status'], 'sending')
            self.assertEqual(len(a.radio.data_queue), 3)
            b.radio.serial.drop_ack = True
            clock.advance(TX_GUARD-1)
            poll()
            self.assertEqual(len(bus['A'].sent), 0)
            clock.advance(1)
            poll()
            self.assertEqual(len(bus['A'].sent), 1)
            self.assertFalse(b.snapshot()['messages'])
            a.process_queue()
            self.assertEqual(row(a, mid)['attempts'], 1)
            clock.advance(TX_GUARD)
            poll()
            self.assertFalse(b.snapshot()['messages'])
            clock.advance(TX_GUARD)
            poll()
            self.assertEqual(row(b, mid)['body'], body)
            self.assertEqual(row(b, mid)['status'], 'received')
            self.assertEqual(row(a, mid)['status'], 'sending')  # Lost ACK, not falsely delivered.
            self.assertEqual(b.snapshot()['radio']['rssi'], -67.5)
            self.assertEqual(b.snapshot()['radio']['snr'], 9.25)
            self.assertEqual(len(bus['B'].sent), 1)
            # Simulate the ACK timeout expiring; resend with the same ID.
            with a.connect() as conn:
                conn.execute('UPDATE messages SET next_try=0 WHERE id=?', (mid,))
            b.radio.serial.drop_ack = False
            a.process_queue()
            self.assertEqual(row(a, mid)['attempts'], 2)
            for _ in range(3):
                clock.advance(TX_GUARD)
                poll()
            poll()
            self.assertEqual(row(a, mid)['status'], 'delivered')
            self.assertEqual(row(a, mid)['transport'], 'LORA')
            self.assertEqual(len(b.snapshot()['messages']), 1)
            # A disconnection is not an available LoRa channel.
            bus['B'].closed = True
            b.read_radio(); b.heartbeat()
            self.assertFalse(b.radio_enabled)
            self.assertEqual(b.mode, 'OFFLINE')
            clock.advance(5)
            b.read_radio(); b.heartbeat()
            self.assertTrue(b.radio_enabled)
            self.assertEqual(b.mode, 'LORA')
            a.stop(); b.stop()

    def test_wrong_zone_and_auto_detection(self):
        clock, bus = Clock(), {}
        r = SerialRadio('B', 'auto', clock=clock,
                        serial_factory=lambda *a, **k: FakeSerial('A', bus),
                        port_finder=lambda: ['/dev/ttyUSB0'])
        r.poll()
        self.assertFalse(r.connected)
        self.assertIn('errada', r.error)
        r.close()
        r = SerialRadio('A', 'auto', clock=clock, port_finder=lambda: ['/dev/ttyUSB0','/dev/ttyUSB1'])
        r.poll()
        self.assertFalse(r.connected)
        self.assertIn('Várias', r.error)


if __name__ == '__main__':
    unittest.main(verbosity=2)
