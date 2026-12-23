"""The generator of random numbers (SplitMix64), which the C backend repeats for the same seed."""
import os
from threading import Lock

MASK = (1 << 64) - 1


class RandomNumbers:
    def __init__(self):
        self.lock = Lock()
        self.state = int.from_bytes(os.urandom(8), "little")

    def seed(self, value):
        with self.lock:
            self.state = value & MASK

    def bits(self):
        """Return the next 64 random bits."""
        with self.lock:
            self.state = value = (self.state + 0x9E3779B97F4A7C15) & MASK
        value = (value ^ value >> 30) * 0xBF58476D1CE4E5B9 & MASK
        value = (value ^ value >> 27) * 0x94D049BB133111EB & MASK
        return value ^ value >> 31

    def below(self, size):
        """Return a number from 0 to size - 1, all equally likely."""
        extra = (1 << 64) % size
        while True:
            value = self.bits()
            if value >= extra:  # Without the first values, the others split evenly.
                return value % size

    def fraction(self):
        return (self.bits() >> 11) * 2.0 ** -53
