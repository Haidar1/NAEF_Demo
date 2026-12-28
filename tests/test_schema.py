import re, pathlib, pytest
pglast = pytest.importorskip("pglast")
SQL = pathlib.Path(__file__).parent.parent.joinpath("db/schema.sql").read_text()

def test_schema_parses():
    assert len(pglast.parse_sql(SQL)) > 30

def test_foreign_keys_point_to_earlier_tables():
    defined, bad = set(), []
    for block in re.split(r"CREATE TABLE ", SQL)[1:]:
        name = block.split("(", 1)[0].strip()
        for ref in re.findall(r"REFERENCES (\w+)\(", block):
            if ref not in defined and ref != name:
                bad.append((name, ref))
        defined.add(name)
    assert not bad, bad

def test_core_tables_exist():
    for t in ["runs","energy_estimates","costs","adaptive_decisions","network_profiles",
              "statistical_analyses","audit_log","model_versions"]:
        assert f"CREATE TABLE {t} " in SQL
