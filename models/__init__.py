"""Model layer (one class per entity of the UML class diagram)."""
from models.user import Admin, Customer, Driver, User, load_user  # noqa: F401
from models.taxi import Taxi  # noqa: F401
from models.booking import Booking  # noqa: F401
from models.trip import Trip  # noqa: F401
from models.payment import Payment  # noqa: F401
from models.activity import Activity  # noqa: F401
