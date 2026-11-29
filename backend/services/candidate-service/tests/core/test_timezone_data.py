"""The time zones the service uses load without a system time-zone database (issue #151).

Windows has no IANA database, so ``zoneinfo`` falls back to the ``tzdata``
package. The search path is emptied here to behave the same on Linux and macOS:
without ``tzdata`` as a dependency, this test fails.
"""

import zoneinfo
from collections.abc import Iterator

import pytest


@pytest.fixture
def no_system_database() -> Iterator[None]:
    zoneinfo.reset_tzpath(to=[])
    try:
        yield
    finally:
        zoneinfo.reset_tzpath()


@pytest.mark.usefixtures("no_system_database")
def test_the_business_time_zone_loads_from_the_tzdata_package() -> None:
    assert zoneinfo.TZPATH == ()
    # no_cache reads the zone afresh and leaves the shared cache alone, so the
    # zones other tests hold stay the same objects.
    zone = zoneinfo.ZoneInfo.no_cache("Asia/Jerusalem")
    assert zone.key == "Asia/Jerusalem"
