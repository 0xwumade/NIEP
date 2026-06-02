# src/cleaning/passes/__init__.py
"""
Individual cleaning passes.  Each pass is a pure function:
    pass_fn(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]

PassResult carries the count of changes made and a description.
"""
from .state_lga_pass    import run as state_lga_pass
from .actor_pass        import run as actor_pass
from .category_pass     import run as category_pass
from .phase_pass        import run as phase_pass
from .coordinate_pass   import run as coordinate_pass
from .duplicate_pass    import run as duplicate_pass
from .early_data_pass   import run as early_data_pass
from .casualty_pass     import run as casualty_pass

__all__ = [
    "state_lga_pass",
    "actor_pass",
    "category_pass",
    "phase_pass",
    "coordinate_pass",
    "duplicate_pass",
    "early_data_pass",
    "casualty_pass",
]
