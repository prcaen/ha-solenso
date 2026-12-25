"""Capteurs binaires Solenso : connexion des passerelles DTU."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import SolensoConfigEntry, SolensoCoordinator
from .entity import dtu_device, link_only, micro_device, station_device


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolensoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = []
    for sid, station in (coordinator.data or {}).items():
        for dtu in station.dtus.values():
            sn = dtu.get("sn") or str(dtu["id"])
            info = link_only(dtu_device(sid, dtu))
            entities.append(DtuConnectivity(coordinator, sid, dtu))
            entities.append(DeviceState(coordinator, sid, sn, info, "warn"))
        for micro in coordinator.micros.get(sid, []):
            sn = micro.get("sn") or str(micro["id"])
            info = link_only(micro_device(sid, micro))
            entities.append(DeviceState(coordinator, sid, sn, info, "connect"))
            entities.append(DeviceState(coordinator, sid, sn, info, "warn"))
    for station_info in coordinator.stations:
        entities.append(StationProblem(coordinator, station_info))
    async_add_entities(entities)


class DeviceState(CoordinatorEntity[SolensoCoordinator], BinarySensorEntity):
    """Connexion ou alerte d'un appareil."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, sid, sn, info, key) -> None:
        super().__init__(coordinator)
        self._sid, self._sn, self._key = sid, sn, key
        self._attr_unique_id = f"{sn}_tree_{key}"
        self._attr_device_info = info
        self._attr_name = "Alerte" if key == "warn" else "Connecté"
        self._attr_device_class = (
            BinarySensorDeviceClass.PROBLEM
            if key == "warn"
            else BinarySensorDeviceClass.CONNECTIVITY
        )

    @property
    def _value(self):
        station = (self.coordinator.data or {}).get(self._sid)
        return station.warns.get(self._sn, {}).get(self._key) if station else None

    @property
    def available(self) -> bool:
        return super().available and self._value is not None

    @property
    def is_on(self) -> bool | None:
        return None if self._value is None else bool(self._value)


class StationProblem(CoordinatorEntity[SolensoCoordinator], BinarySensorEntity):
    """État global de la centrale."""

    _attr_has_entity_name = True
    _attr_name = "État global"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, station) -> None:
        super().__init__(coordinator)
        self._sid = station["id"]
        self._attr_unique_id = f"station_{self._sid}_problem"
        self._attr_device_info = link_only(station_device(station))

    @property
    def available(self) -> bool:
        station = (self.coordinator.data or {}).get(self._sid)
        return super().available and station is not None and bool(station.warns)

    @property
    def is_on(self) -> bool | None:
        station = (self.coordinator.data or {}).get(self._sid)
        if not station or not station.warns:
            return None
        dtu_sns = {d.get("sn") for d in station.dtus.values()}
        return any(
            w.get("warn")
            # La nuit, un micro-onduleur endormi n'est pas une panne.
            or (w.get("connect") is False and (station.daylight or sn in dtu_sns))
            for sn, w in station.warns.items()
        )


class DtuConnectivity(CoordinatorEntity[SolensoCoordinator], BinarySensorEntity):
    """La DTU communique-t-elle avec le cloud ?"""

    _attr_has_entity_name = True
    _attr_translation_key = "dtu_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SolensoCoordinator, sid: int, dtu: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._sid = sid
        self._dtu_id = dtu["id"]
        sn = dtu.get("sn") or str(dtu["id"])
        self._attr_unique_id = f"dtu_{sn}_connected"
        self._attr_device_info = link_only(dtu_device(sid, dtu))

    @property
    def _dtu(self) -> dict[str, Any] | None:
        station = (self.coordinator.data or {}).get(self._sid)
        return station.dtus.get(self._dtu_id) if station else None

    @property
    def available(self) -> bool:
        dtu = self._dtu
        return super().available and dtu is not None and "connect" in (dtu.get("warn_data") or {})

    @property
    def is_on(self) -> bool | None:
        dtu = self._dtu
        return None if dtu is None else bool((dtu.get("warn_data") or {}).get("connect"))
