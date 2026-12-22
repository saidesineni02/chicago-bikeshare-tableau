"""Generate the Tableau workbook (.twbx) from code, so that it can be reviewed and rebuilt.

A .twbx is a zip holding one XML file (.twb) and the extracts it reads. The helpers below write
the parts of that XML this workbook needs. Fields are named the way Tableau names them:
[sum:trips:qk] is SUM([trips]) as a continuous value and [none:rider_type:nk] is a plain category.
"""

from __future__ import annotations

import logging
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from tableauhyperapi import Connection, HyperProcess, TableName, Telemetry

from bikeflow.config import ROOT, Settings

log = logging.getLogger(__name__)

BLUE, ORANGE, RED = "#257de0", "#f47230", "#ec4647"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
NEUTRAL = "#9a9a9a"
WIDTH, HEIGHT = 1300, 850

TRIPS, STATIONS = "federated.trips", "federated.stations"
CAPTIONS = {
    "trip_date": "Trip date", "start_hour": "Start hour", "rider_type": "Rider type",
    "bike_type": "Bike type", "trips": "Trips", "ride_minutes": "Ride minutes",
    "weekday_number": "Weekday number", "day_type": "Day type", "high_f": "High temperature (°F)",
    "rain_in": "Rain (inches)", "snow_in": "Snow (inches)", "wind_mph": "Wind (mph)",
    "day_weather": "Weather that day", "high_temperature": "Temperature range",
    "station_key": "Station id", "station_name": "Station", "lat": "Latitude", "lng": "Longitude",
    "days_in_service": "Days in service", "hour_of_day": "Hour", "hour_order": "Hour order",
    "hour_label": "Hour of day", "avg_departures": "Departures per day",
    "avg_arrivals": "Arrivals per day", "net_bikes": "Net bikes in the hour",
    "running_net_bikes": "Bikes gained since 4 AM",
    "daily_moves": "Arrivals and departures per day",
    "morning_net_bikes": "Morning net bikes", "evening_net_bikes": "Evening net bikes",
    "daily_swing": "Daily swing in bikes", "morning_pattern": "Morning",
    "fill_rank": "Fill rank", "empty_rank": "Empty rank",
}  # fmt: skip
# Numbers that label things and are never added up.
DIMENSIONS = {
    "start_hour",
    "weekday_number",
    "hour_of_day",
    "hour_order",
    "fill_rank",
    "empty_rank",
}
CALCULATIONS = {
    TRIPS: {
        "trips_per_day": ("Trips per day", "SUM([trips]) / COUNTD([trip_date])", "n#,##0"),
        "minutes_per_ride": ("Minutes per ride", "SUM([ride_minutes]) / SUM([trips])", "n0.0"),
        "electric_share": (
            "Electric bike share",
            "SUM(IF [bike_type] = 'electric' THEN [trips] ELSE 0 END) / SUM([trips])",
            "p0%",
        ),
        "member_share": (
            "Member share",
            "SUM(IF [rider_type] = 'member' THEN [trips] ELSE 0 END) / SUM([trips])",
            "p0%",
        ),
    },
    STATIONS: {},
}
COLORS = {
    TRIPS: {
        "rider_type": {"member": BLUE, "casual": ORANGE},
        "day_weather": {
            "Dry": "#f2a600", "Rain or light snow": "#6a4ce2", "Snow, 1+ inch": "#00b894",
        },
    },
    STATIONS: {
        "morning_pattern": {
            "Fills up": BLUE, "Balanced": NEUTRAL, "Empties": RED,
        },
    },
}  # fmt: skip
AGGREGATES = {"sum": "Sum", "avg": "Avg", "none": "None", "tmn": "Month-Trunc", "wd": "Weekday"}
LOCAL_TYPES = {
    "TEXT": "string", "INT": "integer", "INTEGER": "integer", "BIGINT": "integer",
    "BIG_INT": "integer", "DOUBLE PRECISION": "real", "DOUBLE": "real", "DATE": "date",
}  # fmt: skip


def attrs(**values: object) -> str:
    return "".join(
        f" {k.rstrip('_').replace('__', ':').replace('_', '-')}={quoteattr(str(v))}"
        for k, v in values.items()
    )


@dataclass
class Source:
    name: str
    caption: str
    file: str
    columns: dict[str, str]

    def column_xml(self, name: str) -> str:
        if name in CALCULATIONS[self.name]:
            caption, formula, number_format = CALCULATIONS[self.name][name]
            return (
                f"<column{attrs(caption=caption, datatype='real', default_format=number_format)} "
                f"name='[{name}]' role='measure' type='quantitative'>"
                f"<calculation class='tableau' formula={quoteattr(formula)}/></column>"
            )
        kind = self.columns[name]
        measure = kind in ("integer", "real") and name not in DIMENSIONS
        scale = "quantitative" if measure else "nominal" if kind == "string" else "ordinal"
        geo = {"lat": "[Geographical].[Latitude]", "lng": "[Geographical].[Longitude]"}.get(name)
        extra = attrs(semantic_role=geo) if geo else ""
        number = ""
        if kind == "real" and not geo:
            number = attrs(default_format="n#,##0" if name == "high_f" else "n#,##0.0")
        return (
            f"<column{attrs(caption=CAPTIONS[name], datatype=kind)}{number} name='[{name}]' "
            f"role='{'measure' if measure else 'dimension'}'{extra} type='{scale}'/>"
        )

    def xml(self) -> str:
        connection = f"hyper.{self.name.split('.')[1]}"
        colors = "".join(
            f"<encoding attr='color' field='[none:{column}:nk]' type='palette'>"
            + "".join(
                f"<map to='{color}'><bucket>&quot;{escape(value)}&quot;</bucket></map>"
                for value, color in mapping.items()
            )
            + "</encoding>"
            for column, mapping in COLORS[self.name].items()
        )
        names = [*self.columns, *CALCULATIONS[self.name]]
        instances = "".join(instance_xml(f"none:{c}:nk") for c in COLORS[self.name])
        return (
            f"<datasource{attrs(caption=self.caption, inline='true', name=self.name)} "
            "version='18.1'><connection class='federated'><named-connections>"
            f"<named-connection{attrs(caption=self.caption, name=connection)}>"
            f"<connection authentication='auth-none' class='hyper' dbname='Data/{self.file}' "
            "default-settings='yes' schema='Extract' sslmode='' username='tableau_internal_user'/>"
            "</named-connection></named-connections>"
            f"<relation connection='{connection}' name='Extract' table='[Extract].[Extract]' "
            "type='table'/></connection><aliases enabled='yes'/>"
            + "".join(self.column_xml(n) for n in names)
            + instances
            + "<layout dim-ordering='alphabetic' measure-ordering='alphabetic' "
            "show-structure='true'/>"
            f"<style><style-rule element='mark'>{colors}</style-rule></style>"
            "<date-options start-of-week='monday'/></datasource>"
        )


def instance_xml(instance: str) -> str:
    aggregate, column, kind = instance.split(":")
    derivation = "User" if aggregate == "usr" else AGGREGATES[aggregate]
    scale = {"qk": "quantitative", "nk": "nominal", "ok": "ordinal"}[kind]
    return (
        f"<column-instance column='[{column}]' derivation='{derivation}' name='[{instance}]' "
        f"pivot='key' type='{scale}'/>"
    )


def run(text: str, size: int, color: str = INK, bold: bool = False) -> str:
    weight = " bold='true'" if bold else ""
    return f"<run{weight} fontcolor='{color}' fontsize='{size}'>{escape(text)}</run>"


@dataclass
class Sheet:
    """One worksheet. Fields are column instances such as "sum:trips:qk"."""

    name: str
    source: Source
    rows: list[str]
    cols: list[str]
    mark: str
    title: str
    subtitle: str = ""
    encodings: list[tuple[str, str]] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)
    sort: tuple[str, str, str] | None = None
    also_uses: list[str] = field(default_factory=list)
    label: str = ""
    labels_on: bool = False
    styles: dict[str, str] = field(default_factory=dict)
    mark_style: str = ""
    tooltip: list[tuple[str, str]] = field(default_factory=list)
    is_map: bool = False

    def ref(self, instance: str) -> str:
        return f"[{self.source.name}].[{instance}]"

    def shelf(self, instances: list[str]) -> str:
        refs = [self.ref(i) for i in instances]
        return refs[0] if len(refs) == 1 else f"({' / '.join(refs)})" if refs else ""

    def dependencies(self) -> str:
        used = [*self.rows, *self.cols, *(e[1] for e in self.encodings), *self.also_uses]
        used += [f[1] for f in self.tooltip]
        if self.sort:
            used.append(self.sort[1])
        used += [part.split("[")[-1].split("]")[0] for part in self.filter_columns()]
        instances = sorted(set(used))
        columns = {i.split(":")[1] for i in instances}
        for name in list(columns):  # a calculation needs the columns in its formula
            if name in CALCULATIONS[self.source.name]:
                formula = CALCULATIONS[self.source.name][name][1]
                columns |= {c for c in self.source.columns if f"[{c}]" in formula}
        return (
            f"<datasource-dependencies datasource='{self.source.name}'>"
            + "".join(self.source.column_xml(c) for c in sorted(columns))
            + "".join(instance_xml(i) for i in instances)
            + "</datasource-dependencies>"
        )

    def filter_columns(self) -> list[str]:
        return [f.split("column='")[1].split("'")[0] for f in self.filters]

    def xml(self) -> str:
        title = run(self.title, 12, INK, True)
        if self.subtitle:
            title += "<run>Æ&#10;</run>" + run(self.subtitle, 9, MUTED)
        map_xml = "<mapsources><mapsource name='Tableau'/></mapsources>" if self.is_map else ""
        sort = ""
        if self.sort:
            column, using, direction = self.sort
            sort = (
                f"<computed-sort column='{self.ref(column)}' direction='{direction}' "
                f"using='{self.ref(using)}'/>"
            )
        slices = "".join(f"<column>{c}</column>" for c in self.filter_columns())
        # A tooltip can only show fields that are on the sheet, so the rest are added to it here.
        on_sheet = {*self.rows, *self.cols, *(i for _, i in self.encodings)}
        extra = [("tooltip", i) for _, i in self.tooltip if i not in on_sheet]
        encodings = "".join(
            f"<{kind} column='{self.ref(i)}'/>" for kind, i in [*self.encodings, *extra]
        )
        # The titles already say what the columns are, so the extra field labels are hidden.
        style = (
            "<style-rule element='worksheet'>"
            "<format attr='display-field-labels' scope='cols' value='false'/>"
            "<format attr='display-field-labels' scope='rows' value='false'/></style-rule>"
        )
        style += "".join(
            f"<style-rule element='{element}'>{body}</style-rule>"
            for element, body in self.styles.items()
        )
        tooltip = ""
        if self.tooltip:
            lines = "<run>Æ&#10;</run>".join(
                f"<run fontcolor='{MUTED}'>{escape(text)}</run>"
                f"<run bold='true'><![CDATA[<{self.ref(i)}>]]></run>"
                for text, i in self.tooltip
            )
            tooltip = (
                f"<customized-tooltip><formatted-text>{lines}</formatted-text></customized-tooltip>"
            )
        labels = f"<format attr='mark-labels-show' value='{str(self.labels_on).lower()}'/>"
        labels += "<format attr='mark-labels-cull' value='false'/>"
        return (
            f"<worksheet{attrs(name=self.name)}><layout-options><title><formatted-text>{title}"
            "</formatted-text></title></layout-options><table><view><datasources>"
            f"<datasource{attrs(caption=self.source.caption, name=self.source.name)}/>"
            f"</datasources>{map_xml}{self.dependencies()}{''.join(self.filters)}{sort}"
            + (f"<slices>{slices}</slices>" if slices else "")
            + f"<aggregation value='true'/></view><style>{style}</style><panes><pane "
            "selection-relaxation-option='selection-relaxation-allow'><view>"
            f"<breakdown value='auto'/></view><mark class='{self.mark}'/>"
            + (f"<encodings>{encodings}</encodings>" if encodings else "")
            + tooltip
            + self.label
            + f"<style><style-rule element='mark'>{labels}{self.mark_style}</style-rule></style>"
            f"</pane></panes><rows>{self.shelf(self.rows)}</rows>"
            f"<cols>{self.shelf(self.cols)}</cols></table>"
            f"<simple-id uuid='{stable_id(self.name)}'/></worksheet>"
        )


def stable_id(name: str) -> str:
    """The same id on every build, so that a rebuild only changes what really changed."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, "bikeflow/" + name)).upper() + "}"


def keep(source: str, column: str, value: str | None = None, group: int | None = None) -> str:
    """A category filter: one value, or all of them when value is None."""
    level = f"[none:{column}:nk]"
    shared = f" filter-group='{group}'" if group else ""
    if value is None:
        body = (
            f"<groupfilter function='level-members' level='{level}' "
            "user:ui-enumeration='all' user:ui-marker='enumerate'/>"
        )
    else:
        body = (
            f"<groupfilter function='member' level='{level}' member='&quot;{escape(value)}&quot;' "
            "user:ui-domain='database' user:ui-enumeration='inclusive' user:ui-marker='enumerate'/>"
        )
    return f"<filter class='categorical' column='[{source}].{level}'{shared}>{body}</filter>"


def between(source: str, column: str, low: int, high: int) -> str:
    return (
        f"<filter class='quantitative' column='[{source}].[none:{column}:qk]' "
        f"included-values='in-range'><min>{low}</min><max>{high}</max></filter>"
    )


def axis_title(sheet_source: str, instance: str, scope: str, title: str) -> str:
    return (
        f"<format attr='title' class='0' field='[{sheet_source}].[{instance}]' "
        f"scope='{scope}' value={quoteattr(title)}/>"
    )


def ramp(source: str, instance: str, colors: list[str], kind: str, **limits: float) -> str:
    return (
        f"<encoding attr='color' field='[{source}].[{instance}]' type='custom-interpolated'"
        f"{attrs(**limits)}><color-palette custom='true' name='' type='{kind}'>"
        + "".join(f"<color>{c}</color>" for c in colors)
        + "</color-palette></encoding>"
    )


def kpi(source: Source, name: str, title: str, instance: str) -> Sheet:
    value = (
        "<customized-label><formatted-text>"
        f"<run bold='true' fontcolor='{INK}' fontsize='22'>"
        f"<![CDATA[<[{source.name}].[{instance}]>]]></run>"
        "</formatted-text></customized-label>"
    )
    sheet = Sheet(
        name, source, [], [], "Text", title, encodings=[("text", instance)], label=value,
        labels_on=True, filters=overview_filters(),
        mark_style="<format attr='text-align' value='left'/>",
    )  # fmt: skip
    return sheet


def overview_filters() -> list[str]:
    return [keep(TRIPS, "rider_type", group=2), keep(TRIPS, "bike_type", group=3)]


def make_sheets(trips: Source, stations: Source) -> list[Sheet]:
    t, s = trips.name, stations.name
    day_type = keep(s, "day_type", "Workday", group=4)
    net = "avg:morning_net_bikes:qk"
    net_colors = ramp(
        s, net, [RED, "#efefef", BLUE], "ordered-diverging", center=0, min=-12, max=12
    )
    grid = f"<format attr='stroke-color' value='{GRID}'/>"

    thousands = (
        f"<format attr='text-format' field='[{t}].[usr:trips_per_day:qk]' "
        "value='n#,##0,.0K;-#,##0,.0K'/>"
    )

    def bars(name: str, title: str, rank: str, direction: str) -> Sheet:
        return Sheet(
            name, stations, ["none:station_name:nk"], [net], "Bar", title,
            "Average net bikes, 6 to 10 AM",
            encodings=[("color", net), ("text", net)],
            filters=[day_type, between(s, rank, 1, 10)],
            sort=("none:station_name:nk", net, direction), labels_on=True,
            styles={
                "axis": f"<format attr='display' class='0' field='[{s}].[{net}]' scope='cols' "
                "value='false'/>",
                "mark": net_colors,
                "header": "<format attr='width' "
                f"field='[{s}].[none:station_name:nk]' value='215'/>",
                "gridline": "<format attr='line-visibility' value='off'/>",
            },
            tooltip=[("Station: ", "none:station_name:nk"), ("Morning net bikes: ", net),
                     ("Moves per day: ", "avg:daily_moves:qk")],
        )  # fmt: skip

    return [
        kpi(trips, "KPI trips", "Trips", "sum:trips:qk"),
        kpi(trips, "KPI trips per day", "Trips per day", "usr:trips_per_day:qk"),
        kpi(trips, "KPI minutes", "Minutes per ride", "usr:minutes_per_ride:qk"),
        kpi(trips, "KPI members", "Trips by members", "usr:member_share:qk"),
        kpi(trips, "KPI electric", "Electric bikes", "usr:electric_share:qk"),
        Sheet(
            "Trips by month", trips, ["sum:trips:qk"], ["tmn:trip_date:ok"], "Bar",
            "Summer months carry the year", "Trips per month, by rider type",
            encodings=[("color", "none:rider_type:nk")], filters=overview_filters(),
            styles={
                "axis": axis_title(t, "sum:trips:qk", "rows", "Trips"),
                "cell": f"<format attr='text-format' field='[{t}].[tmn:trip_date:ok]' "
                "value='*mmm yy'/>",
                "label": f"<format attr='text-format' field='[{t}].[tmn:trip_date:ok]' "
                "value='*mmm yy'/>",
                "gridline": grid,
            },
            tooltip=[("Month: ", "tmn:trip_date:ok"), ("Rider type: ", "none:rider_type:nk"),
                     ("Trips: ", "sum:trips:qk")],
        ),
        Sheet(
            "Busy hours", trips, ["wd:trip_date:ok"], ["none:start_hour:ok"], "Square",
            "Weekdays peak at commute times, weekends in the afternoon",
            "Average trips per day, by weekday and start hour (0 is midnight)",
            encodings=[("color", "usr:trips_per_day:qk")], filters=overview_filters(),
            styles={
                "header": f"<format attr='width' field='[{t}].[wd:trip_date:ok]' value='80'/>",
                "mark": ramp(t, "usr:trips_per_day:qk", ["#cce3fd", "#257de0", "#0e3d7e"],
                             "ordered-sequential"),
            },
            tooltip=[("Weekday: ", "wd:trip_date:ok"), ("Hour: ", "none:start_hour:ok"),
                     ("Trips per day: ", "usr:trips_per_day:qk")],
        ),
        Sheet(
            "Station map", stations, ["avg:lat:qk"], ["avg:lng:qk"], "Circle",
            "Where bikes gather and run out in the morning",
            "Blue stations gain bikes from 6 to 10 AM, red stations lose them. "
            "Size shows how busy a station is. Click one to see its day.",
            encodings=[("color", net), ("size", "avg:daily_moves:qk"),
                       ("lod", "none:station_name:nk")],
            filters=[day_type], is_map=True, styles={"mark": net_colors},
            mark_style="<format attr='mark-transparency' value='215'/>"
                       "<format attr='has-stroke' value='true'/>"
                       "<format attr='stroke-color' value='#ffffff'/>",
            tooltip=[("Station: ", "none:station_name:nk"), ("Morning net bikes: ", net),
                     ("Evening net bikes: ", "avg:evening_net_bikes:qk"),
                     ("Daily swing: ", "avg:daily_swing:qk"),
                     ("Moves per day: ", "avg:daily_moves:qk")],
        ),
        bars("Fills up", "Remove bikes here", "fill_rank", "DESC"),
        bars("Empties", "Bring bikes here", "empty_rank", "ASC"),
        Sheet(
            "Station day", stations, ["avg:running_net_bikes:qk"], ["none:hour_label:nk"], "Line",
            "How the balance builds through the day",
            "Bikes gained or lost since 4 AM, average per station",
            encodings=[("color", "none:morning_pattern:nk")], filters=[day_type],
            sort=("none:hour_label:nk", "avg:hour_order:qk", "ASC"),
            styles={"axis": axis_title(s, "avg:running_net_bikes:qk", "rows", "Bikes since 4 AM"),
                    "gridline": grid},
            tooltip=[("Hour: ", "none:hour_label:nk"), ("Pattern: ", "none:morning_pattern:nk"),
                     ("Bikes since 4 AM: ", "avg:running_net_bikes:qk")],
        ),
        Sheet(
            "Trips and temperature", trips, ["sum:trips:qk"], ["avg:high_f:qk"], "Circle",
            "Warm days bring more trips", "One dot per day, by that day's high temperature",
            encodings=[("color", "none:day_weather:nk"), ("lod", "none:trip_date:ok")],
            styles={"axis": axis_title(t, "sum:trips:qk", "rows", "Trips that day")
                    + axis_title(t, "avg:high_f:qk", "cols", "High temperature (°F)"),
                    "gridline": grid},
            mark_style="<format attr='mark-transparency' value='190'/>",
            tooltip=[("Date: ", "none:trip_date:ok"), ("Trips: ", "sum:trips:qk"),
                     ("High (°F): ", "avg:high_f:qk"), ("Rain (in): ", "avg:rain_in:qk")],
        ),
        Sheet(
            "Rain at the same temperature", trips, ["usr:trips_per_day:qk"],
            ["none:high_temperature:nk", "none:day_weather:nk"], "Bar",
            "Wet days have fewer trips at any temperature", "Average trips per day",
            encodings=[("color", "none:day_weather:nk"), ("text", "usr:trips_per_day:qk")],
            sort=("none:high_temperature:nk", "avg:high_f:qk", "ASC"), labels_on=True,
            styles={
                "axis": axis_title(t, "usr:trips_per_day:qk", "rows", "Trips per day"),
                "cell": thousands,
                "label": f"<format attr='display' field='[{t}].[none:day_weather:nk]' "
                "value='false'/>",
                "gridline": grid,
            },
            tooltip=[("Temperature: ", "none:high_temperature:nk"),
                     ("Weather: ", "none:day_weather:nk"),
                     ("Trips per day: ", "usr:trips_per_day:qk")],
        ),
        Sheet(
            "Rider type by temperature", trips, ["usr:trips_per_day:qk"],
            ["none:high_temperature:nk"], "Line", "Casual riders react most to the weather",
            "Average trips per day, by rider type",
            encodings=[("color", "none:rider_type:nk")],
            sort=("none:high_temperature:nk", "avg:high_f:qk", "ASC"),
            styles={"axis": axis_title(t, "usr:trips_per_day:qk", "rows", "Trips per day"),
                    "gridline": grid},
            tooltip=[("Temperature: ", "none:high_temperature:nk"),
                     ("Rider type: ", "none:rider_type:nk"),
                     ("Trips per day: ", "usr:trips_per_day:qk")],
        ),
    ]  # fmt: skip


@dataclass
class Zone:
    """A rectangle on a dashboard, in pixels."""

    x: int
    y: int
    w: int
    h: int
    kind: str  # sheet, text, color, filter
    name: str = ""
    param: str = ""
    body: str = ""

    def xml(self, zone_id: int) -> str:
        box = attrs(
            h=round(self.h * 100000 / HEIGHT), id=zone_id, w=round(self.w * 100000 / WIDTH),
            x=round(self.x * 100000 / WIDTH), y=round(self.y * 100000 / HEIGHT),
        )  # fmt: skip
        if self.kind == "text":
            return f"<zone type-v2='text'{box}><formatted-text>{self.body}</formatted-text></zone>"
        extra = attrs(name=self.name)
        if self.kind != "sheet":
            extra += attrs(type_v2=self.kind, param=self.param)
        if self.kind == "filter":
            extra += self.body
        return f"<zone{extra}{box}/>"


def make_dashboards(window: str) -> dict[str, list[Zone]]:
    source = f"Divvy trips, {window}. Weather from NOAA, O'Hare airport."

    def head(title: str, note: str) -> list[Zone]:
        return [
            Zone(16, 8, 1268, 40, "text", body=run(title, 20, INK, True)),
            Zone(16, 48, 1268, 28, "text", body=run(note, 10, MUTED)),
            Zone(16, 820, 1268, 26, "text", body=run(source, 8, MUTED)),
        ]

    pick = " mode='checkdropdown' values='database'"
    names = ["KPI trips", "KPI trips per day", "KPI minutes", "KPI members", "KPI electric"]
    return {
        "Overview": [
            *head("Chicago bike share: a year of trips", "How much the system is used, and when."),
            *[Zone(16 + i * 205, 84, 200, 90, "sheet", n) for i, n in enumerate(names)],
            Zone(1060, 84, 224, 45, "filter", names[0], f"[{TRIPS}].[none:rider_type:nk]", pick),
            Zone(1060, 129, 224, 45, "filter", names[0], f"[{TRIPS}].[none:bike_type:nk]", pick),
            Zone(16, 182, 1130, 310, "sheet", "Trips by month"),
            Zone(1156, 200, 128, 80, "color", "Trips by month", f"[{TRIPS}].[none:rider_type:nk]"),
            Zone(16, 500, 1130, 316, "sheet", "Busy hours"),
            Zone(1156, 518, 128, 70, "color", "Busy hours", f"[{TRIPS}].[usr:trips_per_day:qk]"),
        ],
        "Station balance": [
            *head(
                "Which stations need bikes moved each morning?",
                "Based on trips only. The files do not include dock counts or truck moves.",
            ),
            Zone(16, 82, 700, 734, "sheet", "Station map"),
            Zone(1074, 44, 210, 46, "filter", "Station map", f"[{STATIONS}].[none:day_type:nk]",
                 " mode='dropdown' show-all='false' values='database'"),
            Zone(726, 92, 558, 240, "sheet", "Empties"),
            Zone(726, 336, 558, 240, "sheet", "Fills up"),
            Zone(726, 580, 440, 236, "sheet", "Station day"),
            Zone(1172, 596, 112, 100, "color", "Station day",
                 f"[{STATIONS}].[none:morning_pattern:nk]"),
        ],
        "Weather": [
            *head("How does weather change demand?", "Plan staffing and bike supply by forecast."),
            Zone(16, 82, 1090, 360, "sheet", "Trips and temperature"),
            Zone(1116, 100, 168, 100, "color", "Trips and temperature",
                 f"[{TRIPS}].[none:day_weather:nk]"),
            Zone(16, 450, 640, 366, "sheet", "Rain at the same temperature"),
            Zone(666, 450, 484, 366, "sheet", "Rider type by temperature"),
            Zone(1156, 468, 128, 80, "color", "Rider type by temperature",
                 f"[{TRIPS}].[none:rider_type:nk]"),
        ],
    }  # fmt: skip


def workbook_xml(trips: Source, stations: Source, window: str) -> str:
    sheets = make_sheets(trips, stations)
    dashboards = make_dashboards(window)
    dash_xml, windows = "", ""
    for number, (name, zones) in enumerate(dashboards.items()):
        body = "".join(zone.xml(i) for i, zone in enumerate(zones, start=1))
        dash_xml += (
            f"<dashboard{attrs(name=name)}><style><style-rule element='dash-container'/></style>"
            f"<size maxheight='{HEIGHT}' maxwidth='{WIDTH}' minheight='{HEIGHT}' "
            f"minwidth='{WIDTH}' sizing-mode='fixed'/><zones>{body}</zones>"
            f"<simple-id uuid='{stable_id('dashboard ' + name)}'/></dashboard>"
        )
        viewpoints = "".join(
            f"<viewpoint{attrs(name=z.name)}><zoom type='entire-view'/></viewpoint>"
            for z in zones
            if z.kind == "sheet"
        )
        current = " maximized='true'" if number == 0 else ""
        windows += (
            f"<window class='dashboard'{current}{attrs(name=name)}><viewpoints>{viewpoints}"
            f"</viewpoints><active id='-1'/><simple-id uuid='{stable_id('window ' + name)}'/>"
            "</window>"
        )
    for sheet in sheets:
        # Hidden sheets keep the tab bar to the three dashboards.
        windows += (
            f"<window class='worksheet' hidden='true'{attrs(name=sheet.name)}><cards/>"
            f"<simple-id uuid='{stable_id('window ' + sheet.name)}'/></window>"
        )
    actions = (
        "<actions><action caption='Show the day of the selected station' name='[Action1]'>"
        "<activation auto-clear='true' type='on-select'/>"
        "<source dashboard='Station balance' type='sheet' worksheet='Station map'/>"
        "<command command='tsc:tsl-filter'>"
        "<param name='exclude' value='Empties,Fills up,Station map'/>"
        "<param name='special-fields' value='all'/>"
        "<param name='target' value='Station balance'/></command></action></actions>"
    )
    return (
        "<?xml version='1.0' encoding='utf-8' ?>\n"
        "<workbook original-version='18.1' source-build='2023.3.0 (20233.23.1017.0948)' "
        "source-platform='win' version='18.1' "
        "xmlns:user='http://www.tableausoftware.com/xml/user'>"
        # Tableau 2023.3 rejects newer tags unless the feature that added them is declared here.
        "<document-format-change-manifest><SchemaViewerObjectModel/><SheetIdentifierTracking/>"
        "<SortTagCleanup/><WindowsPersistSimpleIdentifiers/></document-format-change-manifest>"
        f"<datasources>{trips.xml()}{stations.xml()}</datasources>"
        "<mapsources><mapsource name='Tableau'/></mapsources>"
        f"{actions}<worksheets>{''.join(s.xml() for s in sheets)}</worksheets>"
        f"<dashboards>{dash_xml}</dashboards><windows>{windows}</windows></workbook>"
    )


def extract_columns(paths: list[Path], log_dir: Path) -> list[dict[str, str]]:
    """Read column names and types from the extracts, so the workbook always matches them."""
    with HyperProcess(
        Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(log_dir)}
    ) as server:
        result = []
        for path in paths:
            with Connection(server.endpoint, str(path)) as hyper:
                table = hyper.catalog.get_table_definition(TableName("Extract", "Extract"))
                result.append({c.name.unescaped: LOCAL_TYPES[str(c.type)] for c in table.columns})
        return result


def build_workbook(settings: Settings, target: Path | None = None) -> Path:
    target = target or ROOT / "tableau" / "chicago_bikeshare.twbx"
    files = [settings.extracts / "trips_hourly.hyper", settings.extracts / "station_profile.hyper"]
    trip_columns, station_columns = extract_columns(files, settings.data_dir)
    trips = Source(TRIPS, "Trips by hour", files[0].name, trip_columns)
    stations = Source(STATIONS, "Station profile", files[1].name, station_columns)
    first, last = settings.start_date, settings.months()[-1]
    window = f"{first:%B %Y} to {first.fromisoformat(last + '-01'):%B %Y}"

    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(target.stem + ".twb", workbook_xml(trips, stations, window))
        for path in files:
            archive.write(path, f"Data/{path.name}")
    log.info("%s written, %.2f MB", target.name, target.stat().st_size / 1e6)
    return target
