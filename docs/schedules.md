# SOLARWATT schedule actions

Choose one battery, wallbox or smart plug with portal access in the integration options. Call `solarwatt_manager.list_schedule_devices` without a target to see the available Home Assistant device IDs, names and profiles. Use a single Home Assistant device ID for each of the following actions.

## Send a schedule without the card

Use `solarwatt_manager.set_schedule_text` with a single HA device. This example previews the week without a PUT.

```yaml
action: solarwatt_manager.set_schedule_text
data:
  device_id: "<HA battery device ID>"
  preview: true
  schedule: |-
    Mon-Fri 02:00-05:00 charge
    Mon-Fri 17:00-20:00 hold
    Sat,Sun 10:00-12:00 charge
response_variable: proposed
```

Set `preview: false` (the default) to send. Optionally supply `revision: "{{ proposed.revision }}"` from the preview to reject intervening changes. Without an explicit revision the action reads and edits the current week under the device lock. The card's structured `set_schedule` action still requires its original revision.

Every named day is replaced in full. Other days remain unchanged. Use one interval per line, repeat days for additional intervals and use `Sun clear` to remove Sunday. Split overnight slots at 24:00. For plugs and wallboxes use e.g. `Mon-Fri 18:00-22:00` with optional `on`. The parser accepts English weekday names or three-letter abbreviations and German two-letter abbreviations with `Laden`, `Halten`, `Ein` and `löschen`. Empty input, unsupported modes, overlaps and mixing a clear with time windows on the same day are rejected.

Battery schedules support minute precision, for example `Wed 03:00-03:05 hold`.

If the battery portal returns user slots with the same start and mode but different end times, the response lists the affected weekdays in `overlap_days`. The sensor shows both slots. A pending write requires a match of the entire user week. The integration never picks an end time automatically. Other overlaps within the user schedule remain invalid.

To keep only 03:00–03:45 on Wednesday, preview `Wed 03:00-03:45 hold`. Include any other Wednesday slots you want to keep. Check the full preview and use its revision when saving after the pending check has ended. Leaving an affected day untouched raises `schedule_overlap`. New overlapping slots are rejected.

## Read and update a week

Read the full week before editing. The following two steps belong to the same Home Assistant script. The second step **writes to the portal**. Adjust the device and times before running it.

```yaml
sequence:
  - action: solarwatt_manager.get_schedule
    data:
      device_id: "<HA battery device ID>"
    response_variable: schedule
  - action: solarwatt_manager.set_schedule
    data:
      device_id: "<HA battery device ID>"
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

## User schedules and optimization

From 2026.12.2, `days` and the revision describe the user week. The optional `automatic_days` contains a separate seven-day view of slots marked `isUserSchedule: false`. These can overlap your own times. They never enter a preview's editable week or the PUT. A change to automatic times alone does not invalidate your revision. Missing or ambiguous battery ownership still prevents editing.

For example, if Tuesday holds the last user slot, `Tue clear` sends `{}` to the portal. The integration confirms the reset when all seven user days are empty, even if the optimization remains active. A partial edit keeps other user days in the outgoing week.

## Check a delayed battery update

An accepted write can take time to reach the Manager. The first battery check runs about 15 seconds after sending. Plugs and wallboxes are checked immediately. With the **Schedule** diagnostic sensor enabled, further checks run as needed at 15 seconds, 1 minute and 5 minutes from submission, skipping checks already made. Regular profile updates take over after that. A manual `get_schedule` also checks the pending write.

- A write response with `confirmed: true` means the complete user week matched. With `confirmed: false` and `pending: true`, wait for confirmation. The response shows the last observed week. A preview never confirms or sends a write.
- If the initial check fails after the write was accepted, the action reports `schedule_unconfirmed`. Actions without a response also report this error if confirmation is pending. Read the schedule before doing anything else.
- While a change is pending, the integration rejects another write to that device with `schedule_pending`. This includes the text action and other dashboards, even with the sensor disabled. Reads and previews remain available. No write is retried automatically.

**Last mismatch** records the elapsed time at the last differing read. The first match gives an upper bound on when the change became visible. The guard ends on a match or on the first check after 24 hours. Reloading the integration or restarting Home Assistant clears the in-memory guard and measurement. Check the portal before sending more changes after an interruption. This guard cannot block edits made in the SOLARWATT portal itself.

### Compare the submitted and observed weeks

On an enabled **Diagnostics → Schedule** sensor, **Last schedule sent** (`last_sent_schedule`) shows the complete user week after the portal accepts a write. **No schedule** here means a reset was sent. The sensor state shows the latest readback. A preview, an unchanged week or a blocked write leaves the submitted value alone. Reloading the integration or restarting Home Assistant clears this information.

### Release a local lock manually

First check the full portal week with `solarwatt_manager.get_schedule`. If a change is still pending and you have control permission, the response includes `pending_id`. To stop waiting for that specific change, use **Release lock** in the card or call the following action once after reviewing the warning.

```yaml
action: solarwatt_manager.release_schedule_lock
data:
  device_id: "<same HA device ID>"
  pending_id: "<pending_id from get_schedule>"
  confirm: true
```

**The portal can still apply the earlier change later.** The action ends the local check without sending, cancelling or confirming a portal change. A stale ID cannot release a newer lock. Read the week again before editing.
