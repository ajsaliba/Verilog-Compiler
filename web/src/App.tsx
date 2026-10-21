import { useEffect, useState } from "react";
import type { InfoResponse } from "../shared/api.ts";
import { Footer } from "./components/Footer.tsx";
import { Hero } from "./components/Hero.tsx";
import { Playground } from "./components/playground/Playground.tsx";
import { About, Builds, Features, Invite, Links, QuickStart, Rail, WorksWith } from "./components/Sections.tsx";
import { Topbar } from "./components/Topbar.tsx";
import { api } from "./lib/api.ts";
import { usePointerEffects, useReveal } from "./lib/pointer.ts";

export function App() {
  usePointerEffects();
  useReveal();
  const [info, setInfo] = useState<InfoResponse>();
  const [infoError, setInfoError] = useState<string>();
  useEffect(() => {
    api.info().then(setInfo, (e: Error) => setInfoError(e.message));
  }, []);

  return (
    <div id="top" className="min-h-dvh overflow-x-clip">
      <div id="cursor-glow" aria-hidden />
      <a href="#playground" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-accent focus:px-3 focus:py-2 focus:text-on-accent">
        Skip to the playground
      </a>
      <Topbar version={info?.version} />
      <main>
        <Hero />
        <Rail>
          <QuickStart />
        </Rail>
        <Playground info={info} infoError={infoError} />
        <Rail>
          <Features />
          <WorksWith />
          <Builds />
          <Links />
          <About />
        </Rail>
        <Invite />
      </main>
      <Footer version={info?.version} />
    </div>
  );
}
