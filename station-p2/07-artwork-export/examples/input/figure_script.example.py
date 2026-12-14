import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([1, 2, 3], [2, 3, 4])
    ax.set_xlabel('x')
    ax.set_ylabel('y')
    return fig
