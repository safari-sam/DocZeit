from .isik_r4 import build_bundle

# Future adapters (for example MII) register here; they never receive unreviewed items.
ADAPTERS = {'isik_r4': build_bundle}
