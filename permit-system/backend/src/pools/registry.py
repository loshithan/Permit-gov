"""Pool -> supervisor class registry (used by the inline dispatcher and workers)."""
from __future__ import annotations

from ..domain.enums import Pool
from .conformity.agents import ConformitySupervisor
from .divisional_secretariat.agents import DsSupervisor
from .intake.agents import IntakeSupervisor
from .la_permit.agents import LaPermitSupervisor
from .uda_escalation.agents import UdaSupervisor

SUPERVISORS = {
    Pool.INTAKE: IntakeSupervisor, Pool.DIVISIONAL_SECRETARIAT: DsSupervisor, Pool.LA_PERMIT: LaPermitSupervisor,
    Pool.UDA_ESCALATION: UdaSupervisor, Pool.CONFORMITY: ConformitySupervisor,
}
