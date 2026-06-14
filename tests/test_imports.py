def test_import_aidd() -> None:
    import aidd

    assert aidd.__version__


def test_import_pipeline() -> None:
    from aidd.cidd.pipeline import CIDDGenerationPipeline

    assert CIDDGenerationPipeline is not None

