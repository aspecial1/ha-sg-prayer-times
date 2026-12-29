# Singapore Prayer Times

Publishes the MUIS timetable from https://api.prayertimes.sg/ to Home Assistant.
There is nothing to configure. It needs the Mosquitto broker app and the MQTT
integration.

## Sensors

| Entity | State |
| --- | --- |
| `sensor.sg_prayer_subuh` | Today's time (timestamp) |
| `sensor.sg_prayer_syuruk` | Today's time (timestamp) |
| `sensor.sg_prayer_zohor` | Today's time (timestamp) |
| `sensor.sg_prayer_asar` | Today's time (timestamp) |
| `sensor.sg_prayer_maghrib` | Today's time (timestamp) |
| `sensor.sg_prayer_isyak` | Today's time (timestamp) |
| `sensor.sg_prayer_next` | Name of the next prayer (Syuruk is skipped) |
| `sensor.sg_prayer_next_time` | When it is (timestamp) |
| `sensor.sg_prayer_hijri_date` | For example `19 Rejab 1448H` |
| `sensor.sg_prayer_data_until` | Last date held in the saved timetable |

The six time sensors also have a `time` attribute (`19:09`) and a `time_12h`
attribute (`7:09 PM`). They change to the new day at midnight.

## Automation example

```yaml
triggers:
  - trigger: time
    at: sensor.sg_prayer_subuh
    id: subuh
  - trigger: time
    at:
      - sensor.sg_prayer_zohor
      - sensor.sg_prayer_asar
      - sensor.sg_prayer_maghrib
      - sensor.sg_prayer_isyak
    id: other
```

For a trigger before or after a prayer:

```yaml
triggers:
  - trigger: time
    at:
      entity_id: sensor.sg_prayer_maghrib
      offset: "-00:20:00"
```

## How data is kept

This year and next year are downloaded and saved, then refreshed weekly. If the
internet or the API is down, the saved copy is used. If a year has not been
published yet, the download is tried again every 6 hours. When there is no data
for today, the sensors become unavailable instead of showing an old time.
