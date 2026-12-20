"""Read the profile associated with a trusted customer persona."""

from relay.db.domain_repository import DomainRepository
from relay.domain.runtime import DomainRuntime
from relay.domain.types import CustomerProfile, CustomerScope


async def get_customer_profile(runtime: DomainRuntime, scope: CustomerScope) -> CustomerProfile:
    """Return only the current customer's profile after verifying the persona relationship."""
    async with runtime.factory.begin() as session:
        customer, _ = await DomainRepository(session, scope).identity()
        return CustomerProfile.model_validate(customer)
