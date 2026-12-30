import type { Scene } from "../../shared/types";
import catalogue from "../../shared/locations.json";

export type Place = { id: string; setting: Scene["setting"]; name: string; time: NonNullable<Scene["time_of_day"]>; weather: NonNullable<Scene["weather"]>; look: string };
export const PLACES = catalogue as unknown as Place[];
export const placeById = (id: string | null | undefined) => PLACES.find((p) => p.id === id);
export const placePicture = (id: string) => `/locations/${id}.jpg`;

const ORDER = { day: 0, dawn: 1, dusk: 1, night: 2 } as const;
/** The times of day a photographed place can be shown at: its own, or later (it can be darkened, not brightened). */
export const timesFor = (p: Place) =>
  (["dawn", "day", "dusk", "night"] as const).filter((t) => t === p.time || (p.setting !== "room" && ORDER[t] >= ORDER[p.time]));
