"""Number entities for editable number page properties."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NotionConfigEntry
from .editable import NotionEditableEntity, setup_editable

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up numbers."""
    setup_editable(entry, async_add_entities, lambda m: m["type"] == "number", NotionPropertyNumber)


class NotionPropertyNumber(NotionEditableEntity, NumberEntity):
    """A number property; percent numbers are shown (and set) as 0–100 %."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = -1e12
    _attr_native_max_value = 1e12
    _attr_native_step = 0.01

    def _percent(self) -> bool:
        data = self.coordinator.data
        schema_prop = data.schema_by_id.get(self._key) if data is not None else None
        return bool(schema_prop and schema_prop.config.get("format") == "percent")

    @property
    def native_value(self) -> float | None:
        """Return the number."""
        value = self._value()
        if not isinstance(value, (int, float)):
            return None
        return round(value * 100, 10) if self._percent() else value

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Percent numbers get a unit."""
        return "%" if self._percent() else None

    async def async_set_native_value(self, value: float) -> None:
        """Write the number to Notion."""
        await self._write(round(value / 100, 10) if self._percent() else value)
