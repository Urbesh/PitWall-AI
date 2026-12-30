export type Lap = {
  lap: number;
  start_ms: number;
  end_ms: number;
  compound: string;
  pit: boolean;
  checkpoint: boolean;
};
export type Car = { number: number; laps: Lap[] };

// Locate the first crossing strictly after the replay clock.
export function frame(car: Car, time: number) {
  let left = 0,
    right = car.laps.length;
  while (left < right) {
    const mid = Math.floor((left + right) / 2);
    if (car.laps[mid].end_ms <= time) left = mid + 1;
    else right = mid;
  }
  const next: Lap | undefined = car.laps[left];
  const active = next && next.start_ms <= time ? next : undefined;
  const last: Lap | undefined = car.laps[left - 1];
  const fraction = active
    ? (time - active.start_ms) / (active.end_ms - active.start_ms)
    : 0;
  return { car, active, last, fraction, ended: !next };
}

// Schematic loops. The first point of each path is the timing line.
export const paths: Record<number, string> = {
  9550: "M255 300 L490 300 Q514 300 515 276 L525 206 Q526 192 511 185 L400 138 L252 41 Q231 28 210 45 L61 164 Q43 181 63 197 L123 237 Q145 249 171 224 L226 175 Q242 160 266 174 L332 214 Q352 230 332 244 L232 264 Q196 270 185 285 Q175 300 203 300 Z",
  9566: "M290 308 L490 308 Q555 301 510 247 L453 190 Q426 158 400 195 L418 228 Q427 254 391 247 L331 211 L312 148 L337 111 Q343 94 324 87 L164 38 Q143 34 133 50 L56 138 Q41 166 78 177 L111 157 L134 173 L101 227 Q83 262 120 272 L164 238 Q211 193 245 222 Q262 247 215 267 Q187 309 248 308 Z",
  9590: "M294 281 L459 281 L471 266 L491 266 Q574 228 518 165 L418 80 L399 87 L350 51 L293 51 L262 77 L265 114 Q257 133 234 128 L163 93 Q132 79 111 106 L105 143 L130 171 L103 192 Q22 221 63 268 Q78 281 114 281 Z",
  9598: "M297 309 L538 309 L538 203 L408 203 L408 89 L363 89 L363 143 L292 143 L292 113 L251 113 L251 83 L187 83 L174 60 L151 60 L141 40 L74 40 L74 134 L107 175 L97 226 L147 268 L236 268 L261 309 Z",
  9606: "M303 295 L474 295 L527 246 L496 224 L530 176 L510 144 L476 144 L460 77 L357 47 L335 98 L245 76 L165 45 L112 100 L144 126 L71 203 L127 246 L189 181 L263 210 L295 152 L374 168 L344 223 L280 223 L248 274 Z",
};
