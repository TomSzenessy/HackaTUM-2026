import raw from "./data.json";

export const D = raw;
export const N: number = raw.n;
export const LAYOUT = raw.layouts as unknown as Record<string, number[]>;
export const FACTS = raw.facts;
