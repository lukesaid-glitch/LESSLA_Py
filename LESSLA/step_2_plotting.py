import matplotlib.pyplot as plt

def plot_arrays(arrays, t_start=0, t_end=86400, decimate=100):

    components = ["Z", "N", "E"]
    bands = ["L", "B", "H"]

    fig, axes = plt.subplots(3, 3, figsize=(12, 10), sharex=True)

    for i, comp in enumerate(components):
        for j, band in enumerate(bands):
            key = f"WDD_{comp}_{band}"
            t = arrays[key]["time"]
            s = arrays[key]["signal"]

            mask = (t >= t_start) & (t <= t_end)

            t_plot = t[mask][::decimate]
            s_plot = s[mask][::decimate]

            t_hours = (t_plot - t_start) / 3600.0

            ax = axes[i, j]
            ax.plot(t_hours, s_plot, linewidth=0.6)
            ax.set_title(f"{comp} – {band}")

            if i == 2:
                ax.set_xlabel("Time (hours)")
            if j == 0:
                ax.set_ylabel("Amplitude")

    plt.tight_layout()
    plt.show()
