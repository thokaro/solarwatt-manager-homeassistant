# SOLARWATT schedule actions

Choose one battery, wallbox or smart plug with portal access in the integration options. Call `solarwatt_manager.list_schedule_devices` without a target to see the available Home Assistant device IDs, names and profiles. Use a single Home Assistant device ID for each of the following actions.

## Send a schedule without the card

Use `solarwatt_manager.set_schedule_text` with a single HA device. This example previews the week without a PUT.

```yaml
action: solarwatt_manager.set_schedule_text
target:
  device_id: "<HA battery device ID>"
data:
  preview: true
  schedule: |-
    Mon-Fri 02:00-05:00 charge
    Mon-Fri 17:00-20:00 hold
    Sat,Sun 10:00-12:00 charge
response_variable: proposed
```

Set `preview: false` (the default) to send. Optionally supply `revision: "{{ proposed.revision }}"` from the preview to reject intervening changes. Without an explicit revision the action reads and edits the current week under the device lock. The card's structured `set_schedule` action still requires its original revision.

Every named day is replaced in full. Other days remain unchanged. Use one interval per line, repeat days for additional intervals and use `Sun clear` to remove Sunday. Split overnight slots at 24:00. For plugs and wallboxes use e.g. `Mon-Fri 18:00-22:00` with optional `on`. The parser accepts English weekday names or three-letter abbreviations and German two-letter abbreviations with `Laden`, `Halten`, `Ein` and `löschen`. Empty input, unsupported modes, overlaps and mixing a clear with time windows on the same day are rejected.

## Read and update a week

Read the full week before editing. The following two steps belong to the same Home Assistant script. The second step **writes to the portal**. Adjust the device and times before running it.

```yaml
sequence:
  - action: solarwatt_manager.get_schedule
    target:
      device_id: "<HA battery device ID>"
    response_variable: schedule
  - action: solarwatt_manager.set_schedule
    target:
      device_id: "<HA battery device ID>"
    data:
      revision: "{{ schedule.revision }}"
      changes:
        monday:
          - start: "01:00"
            end: "04:45"
            mode: BATTERY_HOLD_CURRENT_SOC
          - start: "05:00"
            end: "06:00"
            mode: BATTERY_CHARGE
        tuesday: []
    response_variable: saved_schedule
```

The example replaces Monday and clears Tuesday for a battery. Use `ON` for a plug or wallbox. An empty list clears a day. The start and end times use the site's local time. Split overnight windows at midnight and use `24:00` only as an end time.

The integration checks the revision again before writing and rejects a conflicting week. A successful response includes `confirmed: true` after the portal returns the expected plan. If confirmation is pending, check the portal before trying again.

## Check a delayed battery update

With the **Schedule** diagnostic sensor enabled, the integration checks pending battery changes for up to 24 hours. **Last mismatch** records the elapsed time at the last differing read. The first matching read gives an upper bound on when the change became visible. The device may apply the schedule at a different time. Reloading the integration or restarting Home Assistant stops the measurement.
