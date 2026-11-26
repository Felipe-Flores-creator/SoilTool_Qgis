# -*- coding: utf-8 -*-
"""Generador pseudoaleatorio determinista para dibujar patrones.

Sólo sirve para dispersar símbolos (gravas, fallas...) de forma estable entre
redibujados: la misma semilla da siempre el mismo dibujo. No tiene ningún uso
de seguridad ni criptográfico.
"""

_MASK64 = 0xFFFFFFFFFFFFFFFF


class StableRng:
    """SplitMix64: rápido, sin estado global y reproducible."""

    def __init__(self, seed=0):
        self._state = int(seed) & _MASK64

    def _next(self):
        self._state = (self._state + 0x9E3779B97F4A7C15) & _MASK64
        z = self._state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
        return z ^ (z >> 31)

    def random(self):
        """Número en [0, 1)."""
        return (self._next() >> 11) / float(1 << 53)

    def uniform(self, a, b):
        return a + (b - a) * self.random()
