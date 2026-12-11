"""Game sensitivity conversion, yaw constants, and physical cm/360 calculations."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GameSpec:
    id: str
    name: str
    yaw: float  # degrees per mouse count at sens=1.0
    default_hfov: float  # horizontal FOV in degrees (16:9)
    sens_decimals: int
    category: str  # "tactical" | "tracking_br"
    default_cm360: float
    sens_unit: str
    notes: str


GAMES: dict[str, GameSpec] = {
    "valorant": GameSpec(
        id="valorant",
        name="Valorant",
        yaw=0.07,
        default_hfov=103.0,
        sens_decimals=3,
        category="tactical",
        default_cm360=41.0,
        sens_unit="",
        notes="Yaw 0.07 | FOV fijo 103° (16:9)",
    ),
    "cs2": GameSpec(
        id="cs2",
        name="CS2 / CS:GO",
        yaw=0.022,
        default_hfov=106.26,
        sens_decimals=3,
        category="tactical",
        default_cm360=42.0,
        sens_unit="",
        notes="Yaw 0.022 | FOV 106.26° (16:9)",
    ),
    "fortnite": GameSpec(
        id="fortnite",
        name="Fortnite (%)",
        yaw=0.005555,
        default_hfov=80.0,
        sens_decimals=1,
        category="tracking_br",
        default_cm360=28.0,
        sens_unit="%",
        notes="Yaw 0.005555 (% X/Y) | FOV 80°",
    ),
    "apex": GameSpec(
        id="apex",
        name="Apex Legends",
        yaw=0.022,
        default_hfov=106.0,
        sens_decimals=2,
        category="tracking_br",
        default_cm360=32.0,
        sens_unit="",
        notes="Yaw 0.022 | FOV 106° por defecto (90=106° 16:9)",
    ),
    "overwatch2": GameSpec(
        id="overwatch2",
        name="Overwatch 2",
        yaw=0.0066,
        default_hfov=103.0,
        sens_decimals=2,
        category="tracking_br",
        default_cm360=30.0,
        sens_unit="",
        notes="Yaw 0.0066 | FOV 103°",
    ),
    "r6": GameSpec(
        id="r6",
        name="Rainbow Six Siege",
        yaw=0.00572957795,
        default_hfov=90.0,
        sens_decimals=1,
        category="tactical",
        default_cm360=38.0,
        sens_unit="",
        notes="Multiplicador 0.02 por defecto | FOV 90°",
    ),
}

CM_PER_INCH = 2.54


def get_game(game_id: str) -> GameSpec:
    """Return a GameSpec by id, defaulting to Valorant if unknown."""
    return GAMES.get(game_id, GAMES["valorant"])


def sens_to_cm360(sens: float, dpi: float, game_id: str) -> float:
    """Convert in-game sensitivity and mouse DPI to physical cm/360."""
    if sens <= 0 or dpi <= 0:
        raise ValueError("La sensibilidad y el DPI deben ser mayores a 0.")
    spec = get_game(game_id)
    counts_per_360 = 360.0 / (sens * spec.yaw)
    return (counts_per_360 / dpi) * CM_PER_INCH


def cm360_to_sens(cm_per_360: float, dpi: float, game_id: str) -> float:
    """Convert physical cm/360 and mouse DPI to in-game sensitivity."""
    if cm_per_360 <= 0 or dpi <= 0:
        raise ValueError("cm/360 y DPI deben ser mayores a 0.")
    spec = get_game(game_id)
    sens = (360.0 * CM_PER_INCH) / (cm_per_360 * spec.yaw * dpi)
    return sens


def convert_sens(sens: float, dpi_from: float, game_from: str, dpi_to: float, game_to: str) -> float:
    """Convert sensitivity between two games and/or DPIs preserving cm/360."""
    cm = sens_to_cm360(sens, dpi_from, game_from)
    return cm360_to_sens(cm, dpi_to, game_to)


def deg_per_count(cm_per_360: float, dpi: float) -> float:
    """Return exact camera rotation in degrees per raw mouse count."""
    if cm_per_360 <= 0 or dpi <= 0:
        raise ValueError("cm/360 y DPI deben ser mayores a 0.")
    return (360.0 * CM_PER_INCH) / (cm_per_360 * dpi)


def compute_edpi(sens: float, dpi: float) -> float:
    """Compute eDPI (sens * DPI)."""
    return sens * dpi


def format_sens(sens: float, game_id: str) -> str:
    """Format sensitivity according to the game's decimal precision and unit."""
    spec = get_game(game_id)
    return f"{sens:.{spec.sens_decimals}f}{spec.sens_unit}"


def format_sens_raw(sens: float, game_id: str) -> str:
    """Format numeric sensitivity without unit suffix (for input fields)."""
    spec = get_game(game_id)
    return f"{sens:.{spec.sens_decimals}f}"
