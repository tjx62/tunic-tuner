import re, unittest

from app.logbuffer import LogBuffer


class LogBufferTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.log = LogBuffer(size=3, clock=lambda: self.now)

    def texts(self):
        return [line['text'] for line in self.log.lines()]

    def test_ring_keeps_the_newest(self):
        for i in range(5):
            self.log.add(i)
        self.assertEqual(self.texts(), ['2', '3', '4'])
        self.assertRegex(self.log.lines()[0]['time'], re.compile(r'^\d\d:\d\d:\d\d$'))

    def test_same_key_within_a_second_replaces(self):
        self.log.add('a', key='colors')
        self.now += 0.5
        self.log.add('b', key='colors')
        self.assertEqual(self.texts(), ['b'])
        self.now += 2
        self.log.add('c', key='colors')
        self.log.add('other')
        self.assertEqual(self.texts(), ['b', 'c', 'other'])


if __name__ == '__main__':
    unittest.main()
