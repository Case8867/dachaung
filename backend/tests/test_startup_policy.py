"""启动策略与迁移命令的回归测试。"""

from types import SimpleNamespace

from app.main import should_migrate_on_startup


def test_development_migrates_on_startup():
    assert should_migrate_on_startup(
        SimpleNamespace(app_env="development", run_migrations_on_startup=True)
    )


def test_production_never_migrates_on_startup():
    assert not should_migrate_on_startup(
        SimpleNamespace(app_env="production", run_migrations_on_startup=True)
    )


def test_explicit_opt_out_in_development():
    assert not should_migrate_on_startup(
        SimpleNamespace(app_env="development", run_migrations_on_startup=False)
    )
