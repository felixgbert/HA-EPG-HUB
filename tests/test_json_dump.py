"""dump_json schreibt in Stuecken - das Ergebnis muss dem von json.dumps() entsprechen."""
import io
import json

import pytest

from xtream_epg.util import dump_json


@pytest.mark.parametrize("data", [
    {}, [], None, 3, "Ä\"\n", {"a": {}, "b": [], 'k"ey\\': [1, 2]}, {1: "x", None: 2},
    {"channels": [{"n": f"Sender {i}", "e": {"m": [[0, "ü", 1.5]]}} for i in range(4001)], "last": True},
    [list(range(3))] * 2000, {str(i): {"x": i} for i in range(4100)}, {"tief": {"liste": list(range(9001))}},
])
def test_same_as_json(data) -> None:
    fh = io.StringIO()
    dump_json(data, fh)
    assert fh.getvalue() == json.dumps(data, ensure_ascii=False, separators=(",", ":"))
