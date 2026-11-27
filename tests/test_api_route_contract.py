"""Public method/path contract captured before splitting the original router."""

from backend.main import create_app


EXPECTED_ROUTES = {
    ("GET", "/api/health"), ("GET", "/api/session"), ("POST", "/api/ws/ticket"),
    ("GET", "/api/diagnostics"), ("GET", "/api/napcat"), ("GET", "/api/runtime/resources"),
    ("GET", "/api/runtime/behavior"), ("PUT", "/api/runtime/behavior"), ("GET", "/api/cache"),
    ("POST", "/api/cache/clear"), ("DELETE", "/api/cache/{cache_id}"), ("GET", "/api/stats"),
    ("POST", "/api/stats/record"), ("PUT", "/api/runtime/resources/{kind}"), ("POST", "/api/runtime/setup"),
    ("GET", "/api/runtime/setup/installer-log"), ("GET", "/api/runtime/setup/{job_id}"),
    ("POST", "/api/internal/shutdown"), ("GET", "/api/plugins"), ("GET", "/api/console-plugins"),
    ("GET", "/api/console-plugins/{plugin_id}/settings"), ("PUT", "/api/console-plugins/{plugin_id}/settings"),
    ("GET", "/api/console-plugins/{plugin_id}/readme"), ("POST", "/api/console-plugins/install-git"),
    ("PUT", "/api/console-plugins/{plugin_id}"), ("PUT", "/api/plugins/{plugin_id}"),
    ("GET", "/api/napcat/qrcode"), ("GET", "/api/media/download"), ("GET", "/api/media/cache"),
    ("GET", "/api/bots"), ("GET", "/api/operations/{operation_id}"), ("POST", "/api/bots"),
    ("DELETE", "/api/bots/{bot_id}"), ("POST", "/api/bots/{bot_id}/command"),
    ("PUT", "/api/bots/{bot_id}/password"), ("PUT", "/api/bots/{bot_id}/port"),
    ("PUT", "/api/bots/{bot_id}/framework"), ("PUT", "/api/bots/{bot_id}/napcat-port"),
    ("GET", "/api/bots/{bot_id}/webui/status"), ("GET", "/api/bots/{bot_id}/napcat/webui"),
    ("GET", "/api/bots/{bot_id}/astrbot/webui"), ("GET", "/api/bots/{bot_id}/astrbot/password"),
    ("PUT", "/api/bots/{bot_id}/astrbot/password"), ("DELETE", "/api/bots/{bot_id}/astrbot/password"),
    ("POST", "/api/bots/{bot_id}/astrbot/password/reset"), ("POST", "/api/bots/{bot_id}/{action}"),
    ("GET", "/api/system"), ("GET", "/api/logs"), ("POST", "/api/logs/clear"),
    ("GET", "/api/official-qqbot"), ("PUT", "/api/official-qqbot/config"),
    ("POST", "/api/official-qqbot/start"), ("POST", "/api/official-qqbot/stop"),
    ("PUT", "/api/official-qqbot/plugins/{plugin_id}"),
}


def test_all_original_routes_keep_their_methods_and_paths():
    paths = create_app().openapi()["paths"]
    actual = {
        (method.upper(), path)
        for path, operations in paths.items()
        if path.startswith("/api/") and not path.startswith("/api/fllbot/")
        for method in operations
    }
    assert actual == EXPECTED_ROUTES


def test_request_validation_contract_remains_available():
    schemas = create_app().openapi()["components"]["schemas"]
    create = schemas["BotCreatePayload"]
    assert create["required"] == ["name", "qq", "port"]
    assert create["properties"]["port"]["minimum"] == 1024
    assert create["properties"]["port"]["maximum"] == 65535
    assert schemas["StatsRecordPayload"]["properties"]["direction"]["pattern"] == "^(received|sent)$"
