import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots()
    fig.subplots_adjust(left=0.16, right=0.94, bottom=0.20, top=0.84)
    x = [0, 1, 2, 3, 4]
    ax.plot(x, [0, 1, 0.5, 1.8, 1.2], marker="o", color="#2166ac", label="alpha")
    ax.plot(x, [0.2, 0.4, 0.9, 0.7, 1.5], marker="s", color="#b2182b", label="beta")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Response (a.u.)")
    ax.set_title("Synthetic response α")
    ax.legend(frameon=False, loc="upper left")
    ax.grid(True, linewidth=0.4, alpha=0.35)
    return fig
