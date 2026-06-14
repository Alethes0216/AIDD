from types import SimpleNamespace


def test_openbiomed_adapter_uses_lazy_import(monkeypatch) -> None:
    from aidd.adapters import openbiomed

    calls = []

    def fake_import_module(name: str):
        calls.append(name)
        if name == "open_biomed.data":
            return SimpleNamespace(
                Molecule=object,
                Protein=object,
                Pocket=object,
                Text=object,
                calc_mol_fragment=lambda molecule: [0],
            )
        raise ImportError(name)

    monkeypatch.setattr(openbiomed, "import_module", fake_import_module)
    apis = openbiomed.load_openbiomed()
    assert apis.Molecule is object
    assert calls == ["open_biomed.data"]


def test_openbiomed_adapter_reports_missing_api(monkeypatch) -> None:
    from aidd.adapters import openbiomed

    monkeypatch.setattr(
        openbiomed,
        "import_module",
        lambda name: SimpleNamespace(Molecule=object),
    )
    try:
        openbiomed.load_openbiomed()
    except openbiomed.OpenBioMedUnavailableError as exc:
        assert "Missing expected OpenBioMed API" in str(exc)
    else:
        raise AssertionError("Expected OpenBioMedUnavailableError")

