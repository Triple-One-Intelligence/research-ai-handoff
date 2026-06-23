// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from 'react';
import { fetchAppConfig, type AppConfig } from '../api';

// Deployment flags fetched once per page load and shared by every consumer.
// Defaults assume a regular (non-demo) install, so tester controls stay hidden
// until the server says otherwise — a failed fetch never exposes demo knobs.
const DEFAULT_CONFIG: AppConfig = {
  demo_mode: false,
  harvesting: false,
  enabled_prompts: null,
  topic_keyword_enabled: true,
};

let cached: AppConfig | null = null;
let pending: Promise<AppConfig> | null = null;

export function loadAppConfig(): Promise<AppConfig> {
  if (cached) return Promise.resolve(cached);
  if (!pending) {
    pending = fetchAppConfig()
      .then((config) => {
        cached = config;
        return config;
      })
      .catch(() => {
        cached = DEFAULT_CONFIG;
        return DEFAULT_CONFIG;
      });
  }
  return pending;
}

/** True while the server is re-harvesting (env HARVESTING) — switches the banner. */
export function useHarvesting(): boolean {
  const [harvesting, setHarvesting] = useState<boolean>(cached?.harvesting ?? false);

  useEffect(() => {
    let active = true;
    loadAppConfig().then((config) => {
      if (active) setHarvesting(config.harvesting ?? false);
    });
    return () => {
      active = false;
    };
  }, []);

  return harvesting;
}

/**
 * Allow-list of prompt (use-case) types the tray should show (server env
 * ENABLED_PROMPTS). `null` means no restriction — show every prompt. Lets a
 * deployment curate which use cases are exposed without a frontend rebuild.
 */
export function useEnabledPrompts(): string[] | null {
  const [enabled, setEnabled] = useState<string[] | null>(cached?.enabled_prompts ?? null);

  useEffect(() => {
    let active = true;
    loadAppConfig().then((config) => {
      if (active) setEnabled(config.enabled_prompts ?? null);
    });
    return () => {
      active = false;
    };
  }, []);

  return enabled;
}

/**
 * Whether the prompt popup shows the free-text topic keyword field (server env
 * TOPIC_KEYWORD_ENABLED). Defaults to true so the field shows unless the server
 * explicitly turns it off — lets a deployment hide it without a frontend rebuild.
 */
export function useTopicKeywordEnabled(): boolean {
  const [enabled, setEnabled] = useState<boolean>(cached?.topic_keyword_enabled ?? true);

  useEffect(() => {
    let active = true;
    loadAppConfig().then((config) => {
      if (active) setEnabled(config.topic_keyword_enabled ?? true);
    });
    return () => {
      active = false;
    };
  }, []);

  return enabled;
}

/** True on demo deployments (server env DEMO_MODE) — gates the header tester controls. */
export function useDemoMode(): boolean {
  const [demoMode, setDemoMode] = useState<boolean>(cached?.demo_mode ?? false);

  useEffect(() => {
    let active = true;
    loadAppConfig().then((config) => {
      if (active) setDemoMode(config.demo_mode);
    });
    return () => {
      active = false;
    };
  }, []);

  return demoMode;
}
