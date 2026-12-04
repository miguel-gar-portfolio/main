"""Optional exploratory plotting helpers.

These Folium and seaborn utilities are not called by ``main.ipynb``; the main
model-comparison diagnostics are defined inline in that notebook.
"""

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import folium
import branca.colormap as cm
from typing import Optional, Tuple
from folium import Element

def test():
    print("If you see this message, the module is working correctly.")

def save_plot(fig, file_name: str, save_path: Optional[str] = "reports/figures", dpi: int = 300):
    """
    Save a Matplotlib figure to a specified path with a given filename and resolution.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        The Matplotlib figure object to save.

    file_name : str
        The name of the file (without extension) to save the figure as.

    save_path : Optional[str], default="reports/figures"
        The directory path where the figure should be saved. If None, saves in the current working directory.

    dpi : int, default=300
        The resolution in dots per inch for the saved figure.

    Returns
    -------
    None
        Saves the figure to disk.
    """
    if save_path:
        full_path = f"{save_path}/{file_name}.jpg"
    else:
        full_path = f"{file_name}.jpg"

    fig.savefig(full_path, dpi=dpi, bbox_inches="tight")

def circles_values_map(
    df: pd.DataFrame,
    lat: str = "latitude",
    lon: str = "longitude",
    value: str = "price",
    zoom_start : int =12,
    outliers_pct : float = 0.01,
    radius = 2,
    fill_opacity = 0.7,
    min_value = None,
    max_value = None,
    title : str ="Geographic distribution of values",
    save_path: Optional[str] = "reports/figures",
    dpi: int = 300
):
    """
    Create an interactive Folium map visualizing a numeric variable across geographic locations.

    This function plots points on a map using latitude and longitude coordinates and encodes
    a selected variable (e.g., price) using a continuous color scale. It also removes extreme
    outliers based on a percentile-based trimming method to improve visualization quality.

    Parameters
    ----------
    df : pd.DataFrame
        Input dataset containing geographic coordinates and a numeric variable.

    lat : str, optional
        Name of the latitude column (default is "latitude").

    lon : str, optional
        Name of the longitude column (default is "longitude").

    value : str, optional
        Name of the numeric column used for color encoding (default is "price").

    zoom_start : int, optional
        Initial zoom level of the map (default is 12).

    outliers_pct : float, optional
        Proportion of extreme values to remove from both tails of the distribution
        (default is 0.01, i.e., 1% total trimmed).

    radius : int, optional
        Radius of the circle markers (default is 2).

    fill_opacity : float, optional
        Opacity of the circle marker fills (default is 0.7).
    
    min_value : float, optional
        Minimum value for the color scale. If not provided, it is set to the minimum of the cleaned data.
    
    max_value : float, optional
        Maximum value for the color scale. If not provided, it is set to the maximum of the cleaned data.

    Returns
    -------
    folium.Map
        Interactive map with circle markers colored according to the selected variable
        and an accompanying color legend.

    Notes
    -----
    - Outliers are removed using percentile trimming (not z-score).
    - Missing values in latitude, longitude, or value columns are dropped.
    - Color scale ranges from blue (low values) to red (high values).
    - Useful for spatial analysis of pricing or other continuous variables.
    """

    lower_bound = None
    upper_bound = None

    # remove outliers
    if max_value is not None:
        if df[value].quantile(outliers_pct / 2) > max_value:
            upper_bound = df[value].quantile(1 - outliers_pct / 2)
        else: 
            upper_bound = max_value

    if min_value is not None:
        if df[value].quantile(outliers_pct / 2) > min_value:
            lower_bound = df[value].quantile(outliers_pct / 2)
        else: 
            lower_bound = min_value

    if upper_bound is None:
        upper_bound = df[value].quantile(1 - outliers_pct / 2) 
    
    if lower_bound is None:
        lower_bound = df[value].quantile(outliers_pct / 2) 

    df_clean = df[
        (df[value] >= lower_bound) &
        (df[value] <= upper_bound)
    ]

    # remove missing values
    df_clean = df_clean.dropna(subset=[lat, lon, value])

    # center map
    m = folium.Map(
        location=[df_clean[lat].mean(), df_clean[lon].mean()],
        zoom_start=zoom_start
    )

    colormap = cm.LinearColormap(
        colors=["blue", "yellow", "red"],
        vmin=lower_bound,
        vmax=upper_bound,
        caption=f"{value}"
    )

    # add points
    for _, row in df_clean.iterrows():
        folium.CircleMarker(
            location=[row[lat], row[lon]],
            radius=radius,
            color=colormap(row[value]),
            fill=True,
            fill_color=colormap(row[value]),
            fill_opacity=fill_opacity,
            popup=f"{value}: {row[value]}"
        ).add_to(m)

    colormap.add_to(m)

    # Title
    title_html = f"""
    <div style="
        position: fixed; 
        top: 10px; left: 20%;
        transform: translateX(-50%);
        z-index: 9999;
        background-color: white;
        padding: 10px 15px;
        border: 2px solid grey;
        border-radius: 6px;
        font-size: 16px;
        font-weight: bold;
        box-shadow: 2px 2px 6px rgba(0,0,0,0.2);
    ">
        {title}
    </div>
    """

    m.get_root().html.add_child(folium.Element(title_html))

    # Save if path is provided
    if save_path:
        m.save(f"{save_path}/circles_values_map_by_{value}.html")

    return m

def boxen_plot_by_category(
    df,
    category_col: str,
    value_col: str,
    y_lim: Optional[Tuple[float, float]] = None,
    figsize: Tuple[int, int] = (12, 6),
    min_observations: int = 10,
    orient : str = "v",
    hue : Optional[str] = None,
    save_path: Optional[str] = None,
    dpi: int = 300,
    title: Optional[str] = None,
    palette: Optional[str] = "viridis"
):
    """
    Create a boxen plot showing the distribution of a numeric variable
    across categories, with optional trimming based on y-axis limits.

    Parameters
    ----------
    df : pandas.DataFrame
        Input dataset.

    category_col : str
        Categorical variable (x-axis).

    value_col : str
        Numeric variable (y-axis).

    y_lim : tuple of (float, float), optional
        If provided, data is filtered to this range before plotting.

    figsize : tuple of (int, int), optional
        Figure size in inches.

    Returns
    -------
    None
        Displays a Seaborn boxen plot.
    """

    df_plot = df.copy()

    # filter out categories with too few observations
    category_counts = df_plot[category_col].value_counts()
    valid_categories = category_counts[category_counts >= min_observations].index   
    df_plot = df_plot[df_plot[category_col].isin(valid_categories)]

    # trim data if y_lim is provided
    if y_lim is not None:
        df_plot = df_plot[
            (df_plot[value_col] >= y_lim[0]) &
            (df_plot[value_col] <= y_lim[1])
        ]

    plt.figure(figsize=figsize)

    order = (
        df_plot.groupby(category_col)[value_col]
        .median()
        .sort_values()
        .index
    )

    sns.boxenplot(
        data=df_plot,
        x=category_col,
        y=value_col,
        orient=orient,
        hue = hue,
        order=order,
        palette=palette
    )

    # still enforce axis limits visually
    if y_lim is not None:
        plt.ylim(y_lim)

    plt.xticks(rotation=45)
    if title:
        plt.title(title)
    else:
        plt.title(f"{value_col} distribution by {category_col}")

    # Save if path is provided
    if save_path:
        save_plot(plt.gcf(), file_name=f"boxen_plot_{category_col}_by_{value_col}", save_path=save_path, dpi=dpi)

    plt.show()

def circle_one_color_map(
    df: pd.DataFrame,
    title: str = "Airbnb Listings Map",
    color: str = "blue",
    zoom_start: int = 12,
    radius: int = 3
) -> folium.Map:
    """
    Create an interactive Folium map showing all Airbnb listings.

    Each point is plotted with the same color.

    Parameters
    ----------
    df : pd.DataFrame
        DataFrame containing:
        - latitude (float)
        - longitude (float)

    title : str, default="Airbnb Listings Map"
        Title displayed on top of the map.

    color : str, default="blue"
        Color of all markers.

    zoom_start : int, default=12
        Initial zoom level of the map.

    radius : int, default=3
        Radius of the circle markers.

    Returns
    -------
    folium.Map
        Interactive map object.
    """

    # Center map
    m = folium.Map(
        location=[df["latitude"].mean(), df["longitude"].mean()],
        zoom_start=zoom_start
    )

    # Plot all points
    for _, row in df.iterrows():
        folium.CircleMarker(
            location=[row["latitude"], row["longitude"]],
            radius=radius,
            color=color,
            fill=True,
            fill_color=color,
            fill_opacity=0.6
        ).add_to(m)

    # Title
    title_html = f"""
    <div style="
        position: fixed; 
        top: 10px; left: 40%;
        transform: translateX(-50%);
        z-index: 9999;
        background-color: white;
        padding: 10px 15px;
        border: 2px solid grey;
        border-radius: 6px;
        font-size: 16px;
        font-weight: bold;
        box-shadow: 2px 2px 6px rgba(0,0,0,0.2);
    ">
        {title}
    </div>
    """

    m.get_root().html.add_child(Element(title_html))

    return m

def violin_plot(
    data: pd.DataFrame,
    x_col: str,
    y_col: str,
    figsize: Tuple[int, int] = (14, 8),
    palette: str = "husl",
    title: str = "Distribution by category",
    hue: Optional[str] = None,
    save_path: Optional[str] = None,
    dpi: int = 300
) -> None:
    """
    Plot a violin plot and optionally save it as an image.

    Parameters
    ----------
    data : pd.DataFrame
        DataFrame containing the data to plot.

    x_col : str
        Categorical column for x-axis.

    y_col : str
        Numerical column for y-axis.

    figsize : tuple[int, int], default=(14, 8)
        Figure size.

    palette : str, default="husl"
        Color palette.

    title : str
        Plot title.

    hue : Optional[str]
        Optional grouping variable.

    save_path : Optional[str], default=None
        If provided, saves the figure to this path (e.g. "plot.png").

    dpi : int, default=300
        Resolution of saved image.

    Returns
    -------
    None
    """

    plt.figure(figsize=figsize)

    sns.violinplot(
        data=data,
        x=x_col,
        y=y_col,
        palette=palette,
        cut=0,
        hue=hue
    )

    plt.title(title, fontsize=16, fontweight="bold")
    plt.xlabel(x_col.replace("_", " ").title())
    plt.ylabel(y_col.replace("_", " ").title())

    plt.xticks(rotation=45, ha="right")
    plt.grid(axis="y", linestyle="--", alpha=0.6)

    plt.tight_layout()

    # Save if path is provided
    if save_path:
        save_plot(plt.gcf(), file_name=f"violin_plot_{y_col}_by_{x_col}", save_path=save_path, dpi=dpi)

    plt.show()