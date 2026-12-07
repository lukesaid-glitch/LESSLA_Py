import os
import glob
import numpy as np
from obspy import read


def process_mseed_to_numpy(mseed_folder, station="WDD", save=False, output_array_folder=None):

    station = station.upper()

    print(f"[INFO] Reading MiniSEED from: {mseed_folder} for station {station}")

    component_paths = {}

    for comp, code in {"Z": "HHZ", "N": "HHN", "E": "HHE"}.items():
        files = glob.glob(os.path.join(mseed_folder, f"*{code}*"))

        if not files:
            raise FileNotFoundError(f"No file found for {code} in {mseed_folder}")

        component_paths[comp] = files[0]
        print(f"[INFO] Found {comp}: {files[0]}")

    arrays = {}


    traces = {}

    for comp, path in component_paths.items():
        st = read(path)
        tr = st[0]

        tr.detrend("linear")

        traces[comp] = tr


    earliest_start = min(tr.stats.starttime for tr in traces.values())

    print(f"[INFO] Earliest component start: {earliest_start}")

    for comp, tr in traces.items():


        gap_seconds = tr.stats.starttime - earliest_start

        n_pad = int(round(gap_seconds * tr.stats.sampling_rate))

        print(
            f"[INFO] {comp}: start={tr.stats.starttime} | "
            f"gap={gap_seconds:.3f} s | padding={n_pad} samples"
        )

        raw_signal = tr.data.astype(float)

        if n_pad > 0:
            raw_signal = np.concatenate([
                np.zeros(n_pad),
                raw_signal
            ])

        raw_time = np.arange(len(raw_signal)) / tr.stats.sampling_rate

        arrays[f"RAW_{comp}"] = {
            "time": raw_time,
            "signal": raw_signal,
            "trace": tr.copy()
        }


        trL = tr.copy().taper(0.01).filter(
            "bandpass",
            freqmin=0.05,
            freqmax=0.1,
            corners=4,
            zerophase=True
        )

        trB = tr.copy().taper(0.01).filter(
            "bandpass",
            freqmin=0.5,
            freqmax=2.5,
            corners=4,
            zerophase=True
        )

        trH = tr.copy().taper(0.01).filter(
            "bandpass",
            freqmin=2.5,
            freqmax=10.0,
            corners=4,
            zerophase=True
        )


        L_signal = trL.data.astype(float)
        B_signal = trB.data.astype(float)
        H_signal = trH.data.astype(float)

        if n_pad > 0:

            L_signal = np.concatenate([
                np.zeros(n_pad),
                L_signal
            ])

            B_signal = np.concatenate([
                np.zeros(n_pad),
                B_signal
            ])

            H_signal = np.concatenate([
                np.zeros(n_pad),
                H_signal
            ])

        L_time = np.arange(len(L_signal)) / tr.stats.sampling_rate
        B_time = np.arange(len(B_signal)) / tr.stats.sampling_rate
        H_time = np.arange(len(H_signal)) / tr.stats.sampling_rate

        arrays[f"{station}_{comp}_L"] = {
            "time": L_time,
            "signal": L_signal
        }

        arrays[f"{station}_{comp}_B"] = {
            "time": B_time,
            "signal": B_signal
        }

        arrays[f"{station}_{comp}_H"] = {
            "time": H_time,
            "signal": H_signal
        }

    print("[INFO] Step 1 complete: 3 RAW + 9 FILTERED traces generated.")
    print("[INFO] Keys returned:", list(arrays.keys()))

    return arrays

