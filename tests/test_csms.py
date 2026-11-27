"""Тесты обработчиков OCPP 1.6.

Каждый обработчик проверяем в двух плоскостях:
  1. корректный ответ протокола (то, что уйдёт станции);
  2. корректное обновление состояния в реестре (то, что увидит дашборд).
"""

from ocpp.v16 import call_result
from ocpp.v16.enums import AuthorizationStatus, RegistrationStatus

from app.registry import registry


async def test_boot_notification_accepts_and_registers(charge_point):
    result = await charge_point.on_boot_notification(
        charge_point_vendor="ABB", charge_point_model="Terra AC"
    )

    assert isinstance(result, call_result.BootNotification)
    assert result.status == RegistrationStatus.accepted
    assert result.interval == 10
    assert result.current_time  # непустая метка времени

    st = registry.stations["CP_1"]
    assert st["vendor"] == "ABB"
    assert st["model"] == "Terra AC"
    assert st["status"] == "Available"
    assert st["online"] is True


async def test_heartbeat_updates_last_seen(charge_point):
    result = await charge_point.on_heartbeat()

    assert isinstance(result, call_result.Heartbeat)
    assert result.current_time
    st = registry.stations["CP_1"]
    assert st["last_heartbeat"]
    assert st["online"] is True


async def test_status_notification_updates_status(charge_point):
    result = await charge_point.on_status_notification(
        connector_id=1, error_code="NoError", status="Charging"
    )

    assert isinstance(result, call_result.StatusNotification)
    st = registry.stations["CP_1"]
    assert st["status"] == "Charging"
    assert st["connector_id"] == 1
    assert st["error_code"] == "NoError"


async def test_meter_values_extracts_latest_power(charge_point):
    meter_value = [
        {"sampled_value": [{"value": "7400", "unit": "W"}]},
        {"sampled_value": [{"value": "7550", "unit": "W"}]},  # берём последнее
    ]
    result = await charge_point.on_meter_values(connector_id=1, meter_value=meter_value)

    assert isinstance(result, call_result.MeterValues)
    st = registry.stations["CP_1"]
    assert st["meter"] == "7550"
    assert st["meter_unit"] == "W"


async def test_meter_values_survives_malformed_payload(charge_point):
    """Битые/пустые показания не должны ронять обработчик — станция важнее данных."""
    result = await charge_point.on_meter_values(connector_id=1, meter_value=[])

    assert isinstance(result, call_result.MeterValues)
    st = registry.stations["CP_1"]
    assert st.get("meter") is None
    assert st["online"] is True


async def test_authorize_accepts_tag(charge_point):
    result = await charge_point.on_authorize(id_tag="RFID-123")

    assert isinstance(result, call_result.Authorize)
    assert result.id_tag_info["status"] == AuthorizationStatus.accepted


async def test_start_transaction_marks_charging(charge_point):
    result = await charge_point.on_start_transaction(
        connector_id=1, id_tag="RFID-123", meter_start=0, timestamp="2026-01-01T00:00:00Z"
    )

    assert isinstance(result, call_result.StartTransaction)
    assert isinstance(result.transaction_id, int)
    assert result.id_tag_info["status"] == AuthorizationStatus.accepted
    assert registry.stations["CP_1"]["status"] == "Charging"


async def test_stop_transaction_resets_station(charge_point):
    # сначала начинаем зарядку, затем останавливаем
    await charge_point.on_start_transaction(
        connector_id=1, id_tag="RFID-123", meter_start=0, timestamp="2026-01-01T00:00:00Z"
    )
    result = await charge_point.on_stop_transaction(
        meter_stop=8200, timestamp="2026-01-01T01:00:00Z", transaction_id=42
    )

    assert isinstance(result, call_result.StopTransaction)
    st = registry.stations["CP_1"]
    assert st["status"] == "Available"
    assert st["session_start"] is None
    assert st["meter"] is None


async def test_full_session_flow(charge_point):
    """Сквозной сценарий одной станции: включение → пульс → зарядка → стоп."""
    await charge_point.on_boot_notification(
        charge_point_vendor="ABB", charge_point_model="Terra"
    )
    await charge_point.on_heartbeat()
    await charge_point.on_start_transaction(
        connector_id=1, id_tag="TAG", meter_start=0, timestamp="2026-01-01T00:00:00Z"
    )
    assert registry.stations["CP_1"]["status"] == "Charging"

    await charge_point.on_stop_transaction(
        meter_stop=5000, timestamp="2026-01-01T00:30:00Z", transaction_id=7
    )
    assert registry.stations["CP_1"]["status"] == "Available"
    assert registry.stations["CP_1"]["online"] is True


async def test_meter_values_ignores_energy_in_mixed_telemetry(charge_point):
    await charge_point.on_meter_values(connector_id=1, meter_value=[
        {"sampled_value": [
            {"value": "83000", "measurand": "Energy.Active.Import.Register", "unit": "Wh"},
            {"value": "7.2", "measurand": "Power.Active.Import", "unit": "kW"},
        ]},
        {"sampled_value": [{"value": "83001", "unit": "Wh"}]},
    ])
    assert registry.stations["CP_1"]["meter"] == "7.2"
    assert registry.stations["CP_1"]["meter_unit"] == "kW"


async def test_energy_only_update_preserves_last_power(charge_point):
    await charge_point.on_meter_values(connector_id=1, meter_value=[
        {"sampled_value": [{"value": "4200", "unit": "W"}]}
    ])
    await charge_point.on_meter_values(connector_id=1, meter_value=[
        {"sampled_value": [{"value": "9000", "unit": "Wh"}]}
    ])
    assert registry.stations["CP_1"]["meter"] == "4200"
    assert registry.stations["CP_1"]["meter_unit"] == "W"
