import datetime as dt
import json

import pytest

from ohmward.timeline import UTC, Recording

T0 = dt.datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def at(minutes):
    return T0 + dt.timedelta(minutes=minutes)


def ukpn(id="INCD-1", state="Unplanned", estimate=None, restored=None, customers=40, calls=3, received=0):
    local = lambda m: None if m is None else at(m).replace(tzinfo=None).isoformat()
    return {"incidentreference": id, "powercuttype": state, "receiveddate": local(received), "creationdatetime": None,
            "geopoint": {"lat": 51.5, "lon": 0.1}, "postcodesaffected": "E1 1", "estimatedrestorationdate": local(estimate),
            "restoreddatetime": local(restored), "nocustomeraffected": customers, "nocallsreported": calls, "statusid": 1}


def npg(id="INCD-9", status=5, postcode="NE1 1AA", updated=0, estimate=180, customers=30, predicted=0, calls=2):
    return {"reference": id, "loggedtime": at(0).isoformat(), "incidentstatus": status, "geopoint": {"lat": 54.9, "lon": -1.6},
            "area": "North East", "estimatedtimetillresolution": at(estimate).isoformat(), "updatedate": at(updated).isoformat(),
            "totalconfirmedpowercut": customers, "totalpredictedpowercut": predicted, "numberofcalls": calls, "customerstagesequence": 1,
            "postcode": [postcode]}


class Feed:
    """Writes a recording the way recorder/record.py does."""

    def __init__(self, folder):
        self.folder = folder

    def passes(self, start, stop, every=3, **up):
        ok = {"ukpn": True, "npg": True, "nged": True, **up}
        with open(self.folder / "passes.log", "a") as f:
            for m in range(start, stop + 1, every):
                f.write(json.dumps({"at": at(m).isoformat(), **ok}) + "\n")

    def see(self, minute, row, network="ukpn", key=None):
        key = key or (row or {}).get("incidentreference") or (row or {}).get("reference")
        with open(self.folder / f"{network}-2026-12-24.jsonl", "a") as f:
            f.write(json.dumps({"seen": at(minute).isoformat(), "key": key, "row": row}) + "\n")

    def read(self, until=None):
        return Recording(self.folder, until=None if until is None else at(until))


@pytest.fixture
def feed(tmp_path):
    return Feed(tmp_path)
