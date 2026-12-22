"""Otto's core read model (P1).

Leaf primitives that more than one module needs live here, so there is one
home per parser and one projection per concept. Nothing in this package
imports from the wider ``otto`` package, so it can be imported from anywhere
without an import cycle.
"""
