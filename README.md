# Singapore Prayer Times for Home Assistant

A Home Assistant app (add-on) that adds MUIS prayer times for Singapore as
sensors, plus a page with a next prayer countdown and a monthly timetable.

## Requirements

- Home Assistant OS, version 2025.10 or later
- The Mosquitto broker app and the MQTT integration

## Install

1. In Home Assistant, go to **Settings > Apps** and open the app store.
2. Open the **⋮** menu, choose **Repositories** and add:

   ```
   https://github.com/aspecial1/ha-sg-prayer-times
   ```

3. Open **Singapore Prayer Times**, install it and start it.

There is nothing to configure.

## Sensors

| Entity | Shows |
| --- | --- |
| `sensor.sg_prayer_subuh` | Subuh time today |
| `sensor.sg_prayer_syuruk` | Syuruk time today |
| `sensor.sg_prayer_zohor` | Zohor time today |
| `sensor.sg_prayer_asar` | Asar time today |
| `sensor.sg_prayer_maghrib` | Maghrib time today |
| `sensor.sg_prayer_isyak` | Isyak time today |
| `sensor.sg_prayer_next` | Next prayer |
| `sensor.sg_prayer_next_time` | Next prayer time |
| `sensor.sg_prayer_hijri_date` | Hijri date |
| `sensor.sg_prayer_data_until` | Last date in the saved timetable |

## Examples

### Play the azan at prayer times

Upload `azan.mp3` and `azan_subuh.mp3` under **Media > My media**, and change
`media_player.living_room` to your speaker in both places.

```yaml
alias: Play Azan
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
actions:
  - action: media_player.volume_set
    target:
      entity_id: media_player.living_room
    data:
      volume_level: 0.4
  - action: media_player.play_media
    target:
      entity_id: media_player.living_room
    data:
      media_content_type: music
      media_content_id: >-
        media-source://media_source/local/{{ 'azan_subuh.mp3' if trigger.id == 'subuh' else 'azan.mp3' }}
mode: single
```

### Turn on a light 20 minutes before Maghrib

```yaml
triggers:
  - trigger: time
    at:
      entity_id: sensor.sg_prayer_maghrib
      offset: "-00:20:00"
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room
```

See [DOCS.md](sg_prayer_times/DOCS.md) for more.

## Data

Times come from the MUIS timetable through
[api.prayertimes.sg](https://api.prayertimes.sg/). They are saved locally, so
the sensors keep working when the internet is down.

Unofficial. Not affiliated with MUIS or prayertimes.sg.

## License

[MIT](LICENSE). This covers the code, not the timetable data.

Built with help from [Claude](https://claude.ai).
