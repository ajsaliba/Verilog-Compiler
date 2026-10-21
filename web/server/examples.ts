// The example scripts shown in the playground's picker. Shared by the Express server
// and the static build (vite.config.ts), so it must not import Express.

import { existsSync } from "node:fs";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import type { Example } from "../shared/api.ts";
import { REPO_ROOT } from "./python.ts";

/** Picker groups; examples not listed here are "Basics". */
export const CATEGORIES: Record<string, string> = {
  vga: "Displays",
  vga_text: "Displays",
  hdmi: "Displays",
  lcd_hd44780: "Displays",
  tft_st7789: "Displays",
  seven_segment: "Displays",
  uart: "Communication",
  i2c_temperature: "Communication",
  ir_nec: "Communication",
  ps2_keyboard: "Communication",
  debounce: "Input & output",
  rotary_encoder: "Input & output",
  keypad: "Input & output",
  pwm: "Input & output",
  ws2812: "Input & output",
  buzzer: "Input & output",
};

/** Every script in examples/ with the first paragraph of its docstring. */
export async function loadExamples(dir = path.join(REPO_ROOT, "examples")): Promise<Example[]> {
  if (!existsSync(dir)) return [];
  const files = (await readdir(dir)).filter((n) => n.endsWith(".py")).sort();
  return Promise.all(
    files.map(async (file) => {
      const source = (await readFile(path.join(dir, file), "utf8")).replace(/^﻿/, "");
      const doc = /^\s*(?:"""|''')([\s\S]*?)(?:"""|''')/.exec(source)?.[1] ?? "";
      const name = file.slice(0, -3);
      const description = doc.split(/\n\s*\n/)[0].trim().replace(/\s*\n\s*/g, " ");
      return { name, description, source, category: CATEGORIES[name] ?? "Basics" };
    }),
  );
}
