import os
import numpy as np
import matplotlib.pyplot as plt
from obspy.signal.trigger import trigger_onset
from numba import njit
day_events = []

from obspy import Trace

def compute_wood_anderson_amplitude(signal, delta):
    tr = Trace(data=signal.astype(np.float64))
    tr.stats.delta = delta
    paz_wa = {
        'poles': [-5.49779 + 5.60886j, -5.49779 - 5.60886j],
        'zeros': [0j],
        'gain': 1.0,
        'sensitivity': 2080
    }
    tr_wa = tr.copy()
    tr_wa.simulate(paz_simulate=paz_wa)
    A_m = np.max(np.abs(tr_wa.data))
    A_mm = A_m * 1000.0

    return A_mm

def run_trigger_detection_in_memory(arrays_dict, output_folder, t_start=0, t_end=86400, show_plots=False):
    global day_events
    day_events = []

    os.makedirs(output_folder, exist_ok=True)

    summary_file_path = os.path.join(output_folder, "trigger_summary.txt")

    @njit
    def power_sta_lta(data, sta_samples, lta_samples, SMOOTH_VAL):
        npts = len(data)
        data_sq = data ** 2
        sta = np.zeros(npts, dtype=np.float64)
        lta = np.zeros(npts, dtype=np.float64)
        cft = np.zeros(npts, dtype=np.float64)

        if sta_samples > npts:
            return sta, lta, cft
        if lta_samples > npts:
            lta_samples = npts

        sta[:sta_samples] = np.mean(data_sq[:sta_samples])
        lta[:lta_samples] = np.mean(data_sq[:lta_samples])

        for t in range(sta_samples, npts):
            sta[t] = (sta[t - 1] * sta_samples - data_sq[t - sta_samples] + data_sq[t]) / sta_samples
            lta[t] = (lta[t - 1] * lta_samples - data_sq[t - lta_samples] + data_sq[t]) / lta_samples
            if lta[t] <= 0:
                cft[t] = 0.0
            else:
                cft[t] = sta[t] / lta[t]
            if cft[t] > cft[t - 1]:
                cft[t] = cft[t - 1] + (cft[t] - cft[t - 1]) / SMOOTH_VAL
            else:
                cft[t] = cft[t - 1] - (cft[t - 1] - cft[t]) / SMOOTH_VAL

        return sta, lta, cft

    def make_event(start, end, max_amp, snr, channel, horiz_amp=None, horiz_amp_time=None, component=None):
        return {
            "start": start,
            "end": end,
            "raw_end": end,  # earliest raw end
            "F": end,
            "duration": end - start,
            "max_amp": max_amp,
            "snr": snr,
            "channels": {channel},
            "horizontal_max_amp": horiz_amp if horiz_amp else max_amp,
            "horizontal_max_amp_time": horiz_amp_time if horiz_amp_time else start,
            "LHET": component in ("LHE",),
            "LHNT": component in ("LHN",),
            "LHZT": component in ("LHZ",),
            "BHET": component in ("BHE",),
            "BHNT": component in ("BHN",),
            "BHZT": component in ("BHZ",),
            "HHET": component in ("HHE",),
            "HHNT": component in ("HHN",),
            "HHZT": component in ("HHZ",)
        }

    def update_event(ev, start, end, max_amp, snr, channel, horiz_amp, horiz_amp_time):
        ev["max_amp"] = max(ev["max_amp"], max_amp)
        ev["snr"] = max(ev["snr"], snr)
        ev["channels"].add(channel)
        if horiz_amp and horiz_amp > ev["horizontal_max_amp"]:
            ev["horizontal_max_amp"] = horiz_amp
            ev["horizontal_max_amp_time"] = horiz_amp_time

    def add_event(B, E, max_amp, snr, channel, horiz_amp=None, horiz_amp_time=None, component=None):

        global day_events
        matched = False
        insert_exit_loop = False

        for i, ev in enumerate(day_events):
            A = ev["start"]
            F = ev["end"]

            if B <= A and E > A and E <= F:
                ev["start"] = B
                update_event(ev, B, E, max_amp, snr, channel, horiz_amp, horiz_amp_time)
                matched = True
                break
            elif B > A and E < F:
                update_event(ev, B, E, max_amp, snr, channel, horiz_amp, horiz_amp_time)
                matched = True
                break
            elif B <= A and E >= F:
                ev["start"] = B
                ev["end"] = E
                update_event(ev, B, E, max_amp, snr, channel, horiz_amp, horiz_amp_time)
                matched = True
                break
            elif B > A and B < F and E >= F:
                ev["end"] = E
                update_event(ev, B, E, max_amp, snr, channel, horiz_amp, horiz_amp_time)
                matched = True
                break
            elif E < A:
                day_events.insert(i, make_event(B, E, max_amp, snr, channel, horiz_amp, horiz_amp_time, component))
                insert_exit_loop = True
                break

        if not matched and not insert_exit_loop:
            day_events.append(make_event(B, E, max_amp, snr, channel, horiz_amp, horiz_amp_time, component))

        day_events.sort(key=lambda x: x["start"])

    def merge_overlaps(index):
        while index < len(day_events) - 1:
            curr = day_events[index]
            nxt = day_events[index + 1]

            if curr["end"] >= nxt["start"]:
                curr["end"] = max(curr["end"], nxt["end"])
                curr["F"] = curr["end"]  # keep F synced
                curr["raw_end"] = max(curr["raw_end"], nxt.get("raw_end", nxt["end"]))
                curr["max_amp"] = max(curr["max_amp"], nxt["max_amp"])
                curr["snr"] = max(curr["snr"], nxt["snr"])
                curr["channels"] |= nxt["channels"]
                del day_events[index + 1]
            else:
                break

    def classify_event(ev):
        weight_map = {"L": 1, "B": 2, "H": 3}
        true_vote = 0
        for ch in ev["channels"]:
            try:
                _, band = ch.split("_")
            except ValueError:
                continue
            true_vote += weight_map.get(band, 0)
        if true_vote >= 11:
            return "True Event", 1
        possible_vote = len(ev["channels"])
        if possible_vote >= 3:
            return "Possible Event", 2
        return "Unlikely Event", 3

    summary_lines = ["Filename, Event, Start Time (s), End Time (s), MaxAmp, SNR, Channel\n"]

    for key, arr_data in arrays_dict.items():
        time = arr_data['time']
        signal = arr_data['signal']

        # robust parsing: station_component_band  e.g. STN_HHZ_B
        parts = key.split('_')
        if len(parts) < 3:
            print(f"[WARN] key format unexpected: {key}, skipping")
            continue

        band_code = parts[-1]
        component = parts[-2]
        station = "_".join(parts[:-2])

        max_idx = int(np.argmax(np.abs(signal)))
        A_max = float(signal[max_idx]) if len(signal) > 0 else 0.0
        max_time = float(time[max_idx]) if len(time) > 0 else 0.0

        delta = float(np.mean(np.diff(time))) if len(time) > 1 else 0.0
        if delta <= 0:
            print(f"[WARN] non-positive delta for {key}, skipping")
            continue

        npts = len(signal)

        # set parameters based on band code (exact same as original)
        if band_code == 'B':
            THRESH_ON = 4.9
            THRESH_OFF = 1
            SHORT_WINDOW = 10
            LONG_WINDOW = 100
            SMOOTH_VAL = 2
            MAX_TRIGGER_DURATION_SEC = 1.5
            ALT_DETRIGGER_FACTOR = 10 ** (np.log(np.sqrt(A_max ** 2)) / 2) if A_max != 0 else 1.0
            PRE_TRIGGER_WINDOW = 0.5
        elif band_code == 'H':
            THRESH_ON = 4.9
            THRESH_OFF = 1
            SHORT_WINDOW = 2
            LONG_WINDOW = 100
            SMOOTH_VAL = 5
            MAX_TRIGGER_DURATION_SEC = 1.9
            ALT_DETRIGGER_FACTOR = 10 ** (np.log(np.sqrt(A_max ** 2)) / 2) if A_max != 0 else 1.0
            PRE_TRIGGER_WINDOW = 0.5
        elif band_code == 'L':
            THRESH_ON = 5
            THRESH_OFF = 1
            SHORT_WINDOW = 10
            LONG_WINDOW = 500
            SMOOTH_VAL = 2
            MAX_TRIGGER_DURATION_SEC = 1.5
            ALT_DETRIGGER_FACTOR = 10 ** (np.log(np.sqrt(A_max ** 2)) / 2) if A_max != 0 else 1.0
            PRE_TRIGGER_WINDOW = 0.5
        else:
            print(f"[WARN] unknown band '{band_code}' in key {key}, skipping")
            continue

        sta_samples = max(1, int(SHORT_WINDOW / delta))
        lta_samples = max(1, int(LONG_WINDOW / delta))  # ensure lta > sta

        sta, lta, cft = power_sta_lta(signal, sta_samples, lta_samples, SMOOTH_VAL)

        on_off = trigger_onset(cft, THRESH_ON, THRESH_OFF)

        print(f"[INFO] {key}: found {len(on_off)} raw triggers; cft max={np.max(cft):.2f}, mean={np.mean(cft):.2f}")

        refined_on_off = []
        pre_trigger_samples = int(PRE_TRIGGER_WINDOW / delta)
        for onset, offset in on_off:
            search_start = max(0, onset - pre_trigger_samples)
            if onset > search_start:
                valley_idx = int(np.argmin(cft[search_start:onset]) + search_start)
            else:
                valley_idx = onset
            refined_on_off.append((valley_idx, offset))

        time_mask = (time >= t_start) & (time <= t_end)
        time_slice = time[time_mask]
        sta_slice = sta[time_mask]
        lta_slice = lta[time_mask]
        signal_slice = signal[time_mask]
        cft_slice = cft[time_mask]

        if show_plots:
            def downsample(arr, max_pts=5000):
                n = len(arr)
                if n <= max_pts:
                    return arr
                idx = np.linspace(0, n - 1, max_pts, dtype=int)
                return arr[idx]

            t_plot = downsample(time_slice)
            sig_plot = downsample(signal_slice)
            sta_plot = downsample(sta_slice)
            lta_plot = downsample(lta_slice)
            cft_plot = downsample(cft_slice)

            # fig, axs = plt.subplots(4, 1, figsize=(12, 10), sharex=True)
            # axs[0].plot(t_plot, sig_plot, lw=1)
            # axs[0].set_ylabel('Amplitude'); axs[0].set_title(f"{key} - Raw Signal")
            # axs[1].plot(t_plot, sta_plot, lw=1); axs[1].set_ylabel('STA'); axs[1].set_title("Short-Term Average")
            # axs[2].plot(t_plot, lta_plot, lw=1); axs[2].set_ylabel('LTA'); axs[2].set_title("Long-Term Average")
            # axs[3].plot(t_plot, cft_plot, lw=1); axs[3].set_ylabel('STA/LTA'); axs[3].set_xlabel('Time (s)'); axs[3].set_title("STA/LTA Trigger Function")
            #
            # # fill refined trigger regions (use full time array for accurate positions)
            # for onset, offset in refined_on_off:
            #     if time[offset] < t_start or time[onset] > t_end:
            #         continue
            #     x1 = max(time[onset], t_start); x2 = min(time[offset], t_end)
            #     for ax in axs:
            #         ax.fill_betweenx([ax.get_ylim()[0], ax.get_ylim()[1]], x1, x2, color='red', alpha=0.3)
            #
            # plt.tight_layout()
            #
            # plt.close(fig)

        for i, (onset, offset) in enumerate(refined_on_off):
            start_time = float(time[onset])
            end_time = float(time[offset])
            seg = signal[onset:offset]

            if len(seg) > 0:
                max_amp = float(np.max(np.abs(seg)))

                A_mm = compute_wood_anderson_amplitude(seg, delta)
            else:
                max_amp = 0.0
                A_mm = 0.0
            max_idx_seg = int(np.argmax(np.abs(seg))) if len(seg) > 0 else 0
            max_time_seg = float(time[onset + max_idx_seg]) if len(seg) > 0 else start_time
            snr = float(cft[onset]) if onset < len(cft) else 0.0
            PAD = 60.0
            raw_start = float(time[onset])
            raw_end = float(time[offset])

            padded_start = max(t_start, raw_start - PAD)
            padded_end = min(t_end, raw_end + PAD)

            channel_with_filter = f"{component}_{band_code}"

            horiz_amp_val = A_mm if ("HHE" in component or "HHN" in component) else None

            add_event(
                padded_start,
                padded_end,
                max_amp,
                snr,
                channel_with_filter,
                horiz_amp=horiz_amp_val,
                horiz_amp_time=max_time_seg,
                component=component
            )

            summary_lines.append(
                f"{key}, Event {i + 1}, Start: {start_time:.3f}, End: {end_time:.3f}, MaxAmp: {max_amp:.2f}, SNR: {snr:.2f}, Channel: {channel_with_filter}\n"
            )

    for idx in range(len(day_events)):
        merge_overlaps(idx)

    for ev in day_events:
        ev["F"] = ev["end"]
        ev["duration"] = ev["F"] - ev["start"]


    for ev in day_events:
        classification, _ = classify_event(ev)
        ev["classification"] = classification

        time_diff = ev["horizontal_max_amp_time"] - ev["start"]
        if time_diff <= 5:
            ev["preliminary_type"] = "N"  # Near
        elif 5 < time_diff <= 60:
            ev["preliminary_type"] = "L"  # Local
        elif 60 < time_diff <= 150:
            ev["preliminary_type"] = "R"  # Regional
        else:
            ev["preliminary_type"] = "T"  # Teleseismic

    true_events = [ev for ev in day_events if ev["classification"] == "True Event"]


    try:
        with open(summary_file_path, "w") as f:
            f.writelines(summary_lines)
    except Exception as e:
        print(f"[WARN] Could not write summary file: {e}")

    merged_file_path = os.path.join(output_folder, "merged_day_events.txt")
    try:
        with open(merged_file_path, "w") as f:
            f.write("Start, F, Duration, MaxAmp, SNR, Channels, Classification, PreliminaryType\n")
            for ev in day_events:
                f.write(
                    f"{ev['start']:.3f}, {ev['F']:.3f}, {ev['duration']:.3f}, "
                    f"{ev['max_amp']:.2f}, {ev['snr']:.2f}, "
                    f"{','.join(ev['channels'])}, {ev['classification']}, "
                    f"{ev.get('preliminary_type', '')}\n"
                )


    except Exception as e:
        print(f"[WARN] Could not write merged_day_events: {e}")

    true_events_path = os.path.join(output_folder, "true_events_only.txt")
    try:
        with open(true_events_path, "w") as f:
            f.write("Start, End, Duration, MaxAmp, SNR, Channels, Classification, PreliminaryType\n")
            for ev in true_events:
                f.write(
                    f"{ev['start']:.3f}, {ev['end']:.3f}, {ev['duration']:.3f}, "
                    f"{ev['max_amp']:.2f}, {ev['snr']:.2f}, "
                    f"{','.join(ev['channels'])}, {ev['classification']}, "
                    f"{ev.get('preliminary_type', '')}\n"
                )
    except Exception as e:
        print(f"[WARN] Could not write true_events_only: {e}")

    print(f"[DONE] {len(day_events)} total events processed.")
    print(f"[INFO] {len(true_events)} TRUE events saved to true_events_only.txt")

    return day_events, true_events






