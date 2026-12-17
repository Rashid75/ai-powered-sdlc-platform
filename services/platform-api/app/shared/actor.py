"""Actor context: who is performing the current request.

Every service call receives an ``Actor`` - no code may assume a single user or role.
The actor is resolved by the identity module (``app.modules.identity.contracts.CurrentActor``);
this module only defines the shape, so technical code can use it without importing modules.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

# Used for rows written by migrations/seed scripts and background jobs, never for a person.
SYSTEM_ACTOR_ID = UUID("00000000-0000-0000-0000-000000000000")

AuthMethod = Literal["local_dev", "oidc", "system"]


class Actor(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    email: str
    display_name: str
    roles: frozenset[str]
    mfa_verified: bool = False
    auth_method: AuthMethod = "local_dev"

    @property
    def is_system(self) -> bool:
        return self.id == SYSTEM_ACTOR_ID


SYSTEM_ACTOR = Actor(
    id=SYSTEM_ACTOR_ID,
    email="system@platform.invalid",
    display_name="Platform (system)",
    roles=frozenset(),
    auth_method="system",
)
