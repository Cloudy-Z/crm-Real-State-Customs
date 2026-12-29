"""Initialize land applicability after model sync without altering Unit history.

Fresh installs seed the same defaults when creating app-owned Unit Types.
This patch runs once on upgrades; subsequent migrations do not override manager
configuration. Empty-land confirmation is never inferred for existing Units.
"""

from real_estate_crm_customs.master_data import ensure_land_type_defaults


def execute():
    return ensure_land_type_defaults()
