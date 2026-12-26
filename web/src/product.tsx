import { useState } from "react";
import { geoAlbers, geoPath } from "d3-geo";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";
import atlas from "us-atlas/states-10m.json";
import { Map, List } from "lucide-react";
import type { Profile, Row, View } from "./types";
import { delta, get, num, params, pct, month } from "./types";
import { largest, Marks, PaneHead, Meter } from "./visual";
import "./product.css";
const topo = atlas as unknown as Topology<{ states: GeometryCollection }>;
const states = feature(topo, topo.objects.states);
states.features = states.features.filter(
  (s) => Number(s.id) < 60 && Number(s.id) !== 2 && Number(s.id) !== 15,
);
const projection = geoAlbers().fitExtent(
  [
    [20, 12],
    [630, 327],
  ],
  states,
);
const shape = geoPath(projection);
const outlines = states.features.map((s) => (
  <path key={s.id} d={shape(s) || ""} />
));
type Port = {
  label: string;
  id: string;
  lat: number;
  lon: number;
  allocated: number;
  actual: number;
  shortfall: number;
  fixed_shortfall: number;
  forecast: number;
};
const anchors: Record<string, [number, number]> = {
  "0708": [569, 34],
  "0901": [551, 169],
  "2304": [413, 306],
  "2402": [121, 288],
  "3801": [322, 104],
  "3802": [378, 29],
};
const total = (n: number) => num(n);
const ports = (r: Row) => r.ports as Port[];
export const product: Profile = {
  name: "Crossing Shift",
  logo: (
    <svg viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg">
      <rect width="40" height="40" rx="11" fill="#bfee69" />
      <path
        fill="none"
        d="M6 13h25l-6-6m9 20H9l6 6"
        stroke="#192720"
        strokeWidth="4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  ),
  eyebrow: "Land freight   /   US inbound",
  title: "Port capacity planner",
  page: "Allocation",
  subtitle:
    "Test how a monthly truck-handling budget holds up across six land ports.",
  palette: ["#bfeb74", "#72c7f4", "#42731c", "#2066a6"],
  color: [0.28, 0.5, 0.1],
  unit: "Trucks",
  levelName: "Monthly network slots",
  groupName: "Port",
  stepName: "month",
  baseName: "Same month last year",
  seriesName: "Inbound truck crossings",
  rowName: "month",
  value: total,
  levelText: total,
  dateText: month,
  meta: () => get("meta"),
  replay: (q, s) => get("replay?" + params(q), s),
  focus: (d) => largest(d.rows, (r) => Number(r.shortfall)),
  kpis: (v) => {
    const s = v.data.summary,
      diff = s.fixed_shortfall - s.shortfall;
    return [
      {
        label: "Uncovered crossings",
        value: num(s.shortfall),
        note: "Across " + s.n + " months",
      },
      {
        label: "Change vs fixed shares",
        value: (diff > 0 ? "−" : diff < 0 ? "+" : "") + num(Math.abs(diff)),
        note:
          diff === 0
            ? "Matches fixed shares"
            : diff > 0
              ? "Fewer uncovered trucks"
              : "More uncovered trucks",
        good: diff === 0 ? undefined : diff > 0,
      },
      {
        label: "Mean absolute error",
        value: num(s.mae),
        note: delta(s.mae, s.baseline_mae),
        good: s.mae === s.baseline_mae ? undefined : s.mae < s.baseline_mae,
      },
      {
        label: "Interval coverage",
        value: pct(s.coverage),
        note: "90% target · monthly volume",
      },
    ];
  },
  extra: ({ row: r, data: d }) => [
    ["Allocated", num(Number(r.allocated))],
    ["Uncovered", num(Number(r.shortfall))],
    ["Fixed-share gap", num(Number(r.fixed_shortfall))],
    ["Total network slots", num(d.level)],
  ],
  methods: [
    [
      "Compare two allocations",
      "The same monthly budget is split by forecast volume or by fixed shares from August 2016 to July 2019. Spare slots cannot move after allocation. The gap sums uncovered crossings at each port.",
    ],
    [
      "Predict arrivals",
      "Trees learn the log change from a calendar-adjusted seasonal anchor. A three-month publication buffer plus a three-month forecast horizon keeps the newest observed month six months behind the target. Earlier forecast errors adjust the 90% band.",
    ],
    [
      "Preserve the total",
      "Integer quotas use largest remainders with port code as a tie-breaker. The data cover inbound trucks only. A slot represents one assumed crossing.",
    ],
  ],
  sideNote:
    "A gap measures crossings above assumed capacity. It cannot establish border delays or observed queues.",
  columns: [
    { label: "Slots", render: (r) => num(Number(r.allocated)) },
    { label: "Uncovered", render: (r) => num(Number(r.shortfall)) },
    { label: "Fixed gap", render: (r) => num(Number(r.fixed_shortfall)) },
  ],
};
export function Inputs(_props: { v: View }) {
  return null;
}
export function Detail({ v }: { v: View }) {
  const [list, toggle] = useState(false),
    [point, inspect] = useState("");
  const r = v.row,
    items = ports(r),
    chosen = items.find((g) => g.id === (point || v.data.group));
  const filter = (id: string) => {
    v.update({ group: v.data.group === id ? "all" : id });
    v.select(r);
  };
  const focus = chosen ?? r;
  return (
    <>
      <PaneHead
        v={v}
        heading="Network allocation"
        desc="Select a port to filter the analysis. Select it again for all six."
      />
      <div className="line options">
        <div className="legend">
          <span>
            <i />
            Within budget
          </span>
          <span>
            <i />
            Uncovered
          </span>
        </div>
        <button
          className="smallButton"
          aria-pressed={list}
          onClick={() => toggle(!list)}
        >
          {list ? <Map /> : <List />}
          {list ? "Map view" : "Port table"}
        </button>
      </div>
      {list ? (
        <div className="scroll mapTable">
          <table>
            <thead>
              <tr>
                <th>Port</th>
                <th>Crossings</th>
                <th>Slots</th>
                <th>Gap</th>
                <th>Fixed gap</th>
              </tr>
            </thead>
            <tbody>
              {items.map((a) => (
                <tr
                  key={a.id}
                  className={a.id === v.data.group ? "chosen" : ""}
                >
                  <td>
                    <button onClick={() => filter(a.id)}>{a.label}</button>
                  </td>
                  <td>{num(a.actual)}</td>
                  <td>{num(a.allocated)}</td>
                  <td>{num(a.shortfall)}</td>
                  <td>{num(a.fixed_shortfall)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mapBox">
          <svg
            className="map"
            viewBox="0 0 660 345"
            aria-label="Monitored US ports"
          >
            <g className="land">{outlines}</g>
            {items.map((a, index) => {
              const [x, y] = projection([a.lon, a.lat])!,
                [ax, ay] = anchors[a.id],
                color = a.shortfall ? "var(--bad)" : "var(--accent)";
              return (
                <g
                  key={a.id}
                  role="button"
                  tabIndex={0}
                  aria-label={a.label}
                  aria-pressed={v.data.group === a.id}
                  className="pin"
                  onPointerEnter={() => inspect(a.id)}
                  onPointerLeave={() => inspect("")}
                  onFocus={() => inspect(a.id)}
                  onBlur={() => inspect("")}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      filter(a.id);
                    }
                  }}
                  onClick={() => filter(a.id)}
                >
                  <path
                    d={"M" + x + " " + y + "L" + ax + " " + ay}
                    stroke={color}
                    fill="none"
                    opacity=".75"
                  />
                  <circle
                    cx={x}
                    cy={y}
                    r={
                      5 +
                      Math.sqrt(
                        a.actual / Math.max(1, ...items.map((pt) => pt.actual)),
                      ) *
                        6
                    }
                    opacity=".36"
                    fill={color}
                  />
                  <circle
                    cx={x}
                    cy={y}
                    r={4}
                    fill={color}
                    stroke="var(--card)"
                  />
                  <rect
                    x={ax - 63}
                    y={ay - 17}
                    width={126}
                    height={37}
                    stroke={chosen?.id === a.id ? color : "var(--grid)"}
                    fill="var(--card)"
                    rx="7"
                  />
                  <text x={ax} y={ay - 2} textAnchor="middle">
                    {a.id === "0901" ? "Buffalo Niagara" : a.label}
                  </text>
                  <text x={ax} y={ay + 13} textAnchor="middle" fill={color}>
                    {num(a.allocated)} slots
                  </text>
                  <g className="mobilePin" aria-hidden="true">
                    <circle
                      stroke={color}
                      strokeWidth="2.5"
                      fill="var(--card)"
                      cx={ax}
                      cy={ay}
                      r={24}
                    />
                    <text x={ax} y={ay + 9} fill={color} textAnchor="middle">
                      {index + 1}
                    </text>
                  </g>
                </g>
              );
            })}
          </svg>
          <div className="portKey">
            {items.map((a, i) => (
              <button
                type="button"
                key={a.id}
                aria-pressed={v.data.group === a.id}
                onClick={() => filter(a.id)}
              >
                <b
                  style={{
                    color: a.shortfall ? "var(--bad)" : "var(--accent)",
                  }}
                >
                  {i + 1}
                </b>
                <span>
                  {a.id === "0901" ? "Buffalo Niagara" : a.label}
                  <strong>{num(a.allocated)} slots</strong>
                </span>
              </button>
            ))}
          </div>
          <span className="credit">US Census · us-atlas</span>
        </div>
      )}
      <Marks
        items={[
          [chosen?.label || "Network", num(focus.actual) + " trucks"],
          ["Allocated", num(Number(focus.allocated))],
          [
            "Uncovered",
            num(Number(focus.shortfall)),
            Number(focus.shortfall) ? "var(--bad)" : "var(--good)",
          ],
        ]}
      />
    </>
  );
}
export function Scenario({ v }: { v: View }) {
  const s = v.data.summary,
    top = Math.max(s.shortfall, s.fixed_shortfall);
  return (
    <div className="summary">
      <h3>Uncovered demand</h3>
      <p>
        {v.meta.groups.find((g) => g.id === v.data.group)?.label} · {s.n} months
      </p>
      <Meter label="Forecast shares" value={s.shortfall} max={top} accent />
      <Meter label="Fixed shares" value={s.fixed_shortfall} max={top} />
      <div className="values">
        <small>Largest monthly gap</small>
        <b>{num(Number(product.focus(v.data).shortfall))}</b>
        <small>Monthly forecast</small>
        <b>{num(v.row.forecast)}</b>
        <small>Fixed gap · {month(v.row.date)}</small>
        <b>{num(Number(v.row.fixed_shortfall))}</b>
      </div>
    </div>
  );
}
