# How Meraki DCA Reacts to 2.4 GHz Co-Channel Interference

CS268 – Wireless Mobile Networks · Category 2: Implementation Project

## Overview

Meraki access points pick their own channels with Dynamic Channel Assignment (DCA), which was previously referred to as Auto RF. DCA is the Cisco Equivalent of AutoRF. 

This project uses two Meraki APs and the public Meraki Dashboard API to investigate three questions:

1. What conditions make DCA move an AP off a congested 2.4 GHz channel?
2. How long does it take to react?
3. Is the channel it moves to actually less congested?

We created co-channel interference by placing a second AP on the same channel and pushing heavy UDP traffic through it. A Python logger polled each AP's channel every 30 seconds and pulled Meraki's event log for channel-change events. It also recorded channel utilization in 5-minute intervals.

## Hardware and software

| Item | Role |
|---|---|
| Cisco Meraki MR44 (`TAR-MR44`, SSID `tarantino`) | Test AP, left on Auto channel |
| Cisco Meraki MR46 (`PCHY-AP46`, SSID `pchy`) | Interferer AP, pinned to a channel |
| Switch port feeding the APs | Lets an AP be brought up or down remotely |
| Laptop (macOS) | Runs the logger |
| Second laptop (Windows) | Generates UDP traffic through the interferer AP |
| Phone | Extra client for association tests |
| Python 3, `meraki` SDK, `pandas` | Logger and analysis |
| Meraki Dashboard | Configuration, channel status, event log, utilization |

## Cost breakdown

No funding was available. All hardware was already owned. Cost for owner was 0. Actual estimated cost below. 

| Item | Qty | Cost |
|---|---|---|
| Meraki MR44 | 1 | $900 |
| Meraki MR46 | 1 | $1400 |
| Meraki licenses | 2 | $500 |
| Switch / PoE | 1 | $200 |
| Laptops, phone | – | $2000 (unless publicly used) |
| Python, meraki SDK, pandas | – | $0 (open source) |
| Meraki Dashboard API | – | $0 (included with license) |
| **Total spent for this project** | | **$13000** |

**NOTE**: Do note this experiment can be reproduced WITHOUT Meraki Equipment. It is sufficient to own two APs, of any brand, ideally ones you can configure channel assignment on, and check when the channel changes by monitoring your device's wireless connection. Once the channel changes, the wireless connectivity details on your client will change as well. 

## Files

| File | What it does |
|---|---|
| `meraki_wireless_logger.ipynb` | Polls 2.4 GHz channel, width and power for each AP every 30 s, pulls channel-change events from the event log, pulls utilization every 5 minutes, prints changes live, saves to CSV |
| `meraki_logger.py` | Script version of the logger. Same functionality but lets you type timestamped markers while it runs to better identify triggers for changes |
| `blast.py` / `blast.ps1` | UDP traffic generators used to load the interferer AP (iperf preferred if two clients on same LAN available) |
| `status.csv` | Each AP's 2.4 GHz channel, width and power, every 30 s |
| `util.csv` | Channel utilization (Wi-Fi, non-Wi-Fi, total) per AP, in 5-minute intervals |
| `events.csv` | Channel-change events from the Meraki event log |

## How to replicate

### 1. Dashboard setup

1. Put the two APs in **separate Dashboard networks**: one for the test AP, one for the interferer. In the same network, DCA plans channels for both APs together so they will almost always be on different auto-channels which is ideal in most scenarios, but not for this experiment. In separate networks, the test AP treats the interferer as an outside neighbor, so there is a higher chance they may share the same channel on auto (making it easier for testing). 
2. Create one 2.4 GHz-only SSID per network. We used `tarantino` for the MR44 and `pchy` for the MR46.
3. Set the **test AP to Auto channel**. Manually configure the **interferer to a fixed channel corresponding to the same channel the test AP is on**.
4. Generate an API key (Dashboard → My Profile → API access).
5. ORG_ID is located at the bottom of the dashboard page. 

### 2. Run the logger

```bash
pip install meraki pandas
export MERAKI_API_KEY=<your key>
```

Open `meraki_wireless_logger.ipynb`, set `ORG_ID`, and run all cells. The logger:

- polls every 30 s and stops after 60 min (or when you press the stop button),
- prints each AP's channel on every poll,
- prints `*** CHANNEL CHANGE` when a polled channel differs from the previous poll,
- prints `>>> EVENT` when Meraki logs a channel-change event,
- only logs events that happen after you start it, and logs each event once,
- saves `status.csv`, `util.csv` and `events.csv` on every poll.

Re-run the first cell before each trial so the start time resets.

**Or use the script** (set `ORG_ID` at the top of the file first):

```bash
python meraki_logger.py --list-networks   # show network IDs and how many APs each has
python meraki_logger.py                   # log every network that has an AP
```

- Type a note and press Enter at any time (for example `downloading game` or `blast`) to save a timestamped marker.
- Press Ctrl+C to stop.
- Each run writes `status_<timestamp>.csv`, `util_<timestamp>.csv`, `events_<timestmap>.csv` and `markers_<timestamp>.csv` to `logs/`. 

### 3. Run a trial

1. Wait until the test AP settles on its channel, then pin the interferer to the **same** channel.
2. Connect the traffic laptop to the interferer's SSID and start the UDP blast. Write down the start time.
3. Watch the logger for up to 60 minutes.
4. A trial counts as a **move** if the test AP changes channel more than 3 minutes after the trial starts, with no manual change at that time. The first 3 minutes are skipped because that's when the channels are being set by hand.

## Results

Trials were run between 2026-11-09 and 2026-11-23.

### Summary

| | |
|---|---|
| Trials | **26** (15 same network, 11 separate networks) |
| Automatic channel changes triggered by DCA | **6** (5 same network, 1 separate networks) |
| Shared-channel trials with NO channel changes despite saturated channels | **15** |
| Time on a shared channel before a move | **mean 34.1 min**, median 30.9 min, range 5.6–65.3 min |
| Fastest move | **4 min 37 s** after 'blast' start (2026-11-22, separate networks) |
| Forced recalculations | 3, of which 1 caused a move |
| 5 GHz channel changes | 0 |

### Results by shared channel

| Shared channel | Trials | Total time on the shared channel | channel changes | Trials with no move |
|---|---|---|---|---|
| 11 | 9 | 4.8 h | 5 | 4 |
| 1 | 7 | 9.9 h | 1 | 6 |
| 6 | 6 | 3.2 h | **0** | 6 |

- **5 of the 6 channel changes came off channel 11. None came off 6,** even though the APs shared 6 for over 3 hours at 45–85% utilization.

In one of the most recent trials, we see that the APs shared channel 6 for over 3 hours at 45-85% utilization. This is because traffic on channel 6 spills into channels 1-5 and 7-11. Though in theory, channels 1,6, and 11 minimize overlap, in practice the dashboard showed consistently high utilization across all channels during these trials. This was not recorded in any log or csv because it came from the Dashboard's GUI. The algorithm looks for a specific x% of improvement, and if all channels are utilized, then there is no available one to move too. 


### Automatic channel changes

| Time (UTC) | AP | Move | Setup | Time on shared channel before move | Meraki's stated reason |
|---|---|---|---|---|---|
| 2026-11-10 07:31:47 | MR46 | 11 → 1 | Same network | 57.6 min | Co-channel neighbor score 0 → 100, channel quality +66% |
| 2026-11-11 23:54:55 | MR46 | 11 → 1 | Same network | 32.3 min | Dashboard shows only "Auto Channel Update" |
| 2026-11-12 05:05:16 | MR44 | 11 → 1 | Same network | 65.3 min | Rogue duty cycle 34% → 3%, co-channel 0 → 100, quality +68% |
| 2026-11-12 05:37:08 | MR44 | 1 → 11 | Same network | 14.5 min | Co-channel 0 → 100, quality +72% |
| 2026-11-12 07:42:23 | MR44 | 11 → 1 | Same network | 29.5 min | Rogue duty cycle 35% → 5%, co-channel 0 → 100, quality +66% |
| 2026-11-22 17:57:39 | MR44 | 11 → 6 | Separate networks | 5.6 min (4 min 37 s after blast start) | "Channel changed to improve network performance" (reason code 6) |

All automatic channel changes were confirmed against the Dashboard event log export (which is in PST, UTC−8). 

### Channel changes while the logger was not running 

The Dashboard event log shows six more DCA channel changes outside our logged trials. They aren't counted above:

| Time (UTC) | AP | Dashboard reason |
|---|---|---|
| 2026-11-11 22:52:44 | MR46 | Auto Channel Update |
| 2026-11-14 22:58:22 | not listed | Auto Channel Update |
| 2026-11-15 05:44:29 | not listed | Auto Channel Update |
| 2026-11-16 06:16:54 | MR44 | Channel set for new AP (reason code 1, after moving it to its own network) |
| 2026-11-18 07:05:58 | MR44 | Channel changed to avoid jammed channel (reason code 3) |
| 2026-11-21 07:17:59 | MR44 | Channel changed to improve network performance (reason code 6) |

Reason codes mean: **1** = new AP, **3** = jammed channel, **6** = improve network performance.

### Reaction time and reporting lag (2026-11-22 trial)

| Step | Time |
|---|---|
| Blast start → AP changes channel (event timestamp) | ~4 min 37 s |
| AP changes → change visible on the Dashboard | ~52 s |
| AP changes → change visible in an API poll | ~80 s |

Across all trials, the polled channel lagged the event timestamp by 40–93 s. 

### Was the new channel less congested?

Yes, in the one separate-network move. After MR44 moved from 11 to 6, its channel stayed at **5–11% total utilization** with about 1% non-Wi-Fi for the rest of the day. MR46, still on 11, stayed at **17–30%** with 11–17% non-Wi-Fi. All of the DCA changes triggered showed improvement in channel quality. 

### Utilization / interference alone did not predict a channel change

- In two separate-network trials on 2026-11-21, both APs sat on channel 11 at **65–81% utilization for about 35 minutes**, and neither moved.
- In the 2026-11-22 trial, MR44 moved after 4.5 minutes. 
- In five separate-network trials with both APs on channel 6 at 45–85% utilization, no AP moved.

This fits DCA's documented behavior: it channel changes only when another channel meets a certain threshold specified by the algorithm. 

## Why the results are hard to reproduce

1. **DCA is occasionally, unpredictable** It weighs several inputs (co-channel neighbors, rogue duty cycle, channel quality) using an internal algorithm to which the parameter values are unknown. 
2. **Sometimes there's no better channel.** In several trials, the Dashboard's RF spectrum view showed high utilization across all 2.4 GHz channels. If every channel is poor, then DCA will not trigger a change. 
3. **Channel 6 contaminates both neighbors.** Channel 6 sits between 1 and 11. When passing large amounts of traffic, the dashboard shoowed utilization across channels 1-5 and 7-11 spike, as high as 97% for some. 
4. **The Test AP's 'Auto' channel cannot be hardcoded nor nudged**
   - If it picks channel 11 (Auto) and channel 11 IS the best channel, channels 1 and 6 are a little more congested, then no amount of traffic will trigger a channel change. We also cannot move the AP to use 1 (Auto) or 6 (Auto). Even though there is a built in feature to exclude channels from the DCA selection, that did not work. This was attempted multiple times, on different APs, different days, after reboots, etc.
   - The same issue happens on other channels depending on the day and time. While DCA is unpredictable, the RF environment is ever-changing and 2.4 Ghz is much more saturated than 5 Ghz is. 
 - Swapping roles (using MR46 as the test AP) works until the same issue occurs where we simply cannot get a channel to change. 
5. **Same-network and separate-network behavior differs.** Same-network channel changes were logged as `ai_rrm_lite_auto_rf_channel_change` with a detailed reason. The separate-network move was logged as `auto_rf_channel_change` with only a numeric reason code. DCA seems to coordinate APs in the same network rather than react to them as outside interference.
6. **The RF environment isn't controlled.**
7. **The sample is small.** We would require controlled testing (i.e a stable RF environment) across multiple days with dedicated test devices. 

## Limitations

- Two APs and one traffic source in one home. This is not an enterprise deployment.It is entirely possible DCA would have been easier to trigger if there were more APs in close proximity to one another. 
- Only the public Dashboard API was used.
- 2.4 GHz only. Unable to reproduce on 5 Ghz. 

## Future work

- Separate the APs into different rooms and lower transmit power, to reduce adjacent-channel spillover.
- Capture an RF spectrum screenshot at the start and end of each trial.
- Use a non-Wi-Fi interferer (such as a microwave) as a separate test condition.
