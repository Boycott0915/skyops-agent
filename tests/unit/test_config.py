from skyops.core.config import Settings


def test_integrations_are_safe_by_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.llm_enabled is False
    assert settings.real_device_write_enabled is False
    assert settings.is_production is False


def test_production_environment() -> None:
    settings = Settings(_env_file=None, app_env="production")
    assert settings.is_production is True
