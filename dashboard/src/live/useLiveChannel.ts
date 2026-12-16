/**
 * React hook around the live channel (liveClient.js, copied unchanged from the
 * old dashboard so the network results N7-N14 still describe this code).
 *
 * The clinician subscribes to one patient's live session: frames (angle, state,
 * reps), the stick-figure pose and session events, over a WebSocket.
 */
import { useEffect, useRef, useState } from "react";
import { getLiveTicket } from "@/api";
import { LiveClient } from "./liveClient.js";

export type LiveStatus = "offline" | "connecting" | "live" | "reconnecting" | "refused";

export interface LiveFrame {
  timestamp: number;
  joint_angle: number | null;
  state: string;
  rep_count: number;
  fault: string | null;
  seq: number;
  level: number;
}

export interface LiveEvent {
  name: string;
  data?: { joint_ids?: number[]; faults?: string[]; [key: string]: unknown };
}

export interface LiveChannel {
  status: LiveStatus;
  detail: string;
  level: number;
  publisherOnline: boolean | null;
  latest: LiveFrame | null;
  angles: { t: number; angle: number }[];
  pose: [number, number, number][];
  jointIds: number[];
  events: LiveEvent[];
  frameAgeMs: number | null;
}

const MAX_POINTS = 300;

export function useLiveChannel(patientId: string | null): LiveChannel {
  const [status, setStatus] = useState<LiveStatus>("offline");
  const [detail, setDetail] = useState("");
  const [level, setLevel] = useState(0);
  const [publisherOnline, setPublisherOnline] = useState<boolean | null>(null);
  const [latest, setLatest] = useState<LiveFrame | null>(null);
  const [angles, setAngles] = useState<{ t: number; angle: number }[]>([]);
  const [pose, setPose] = useState<[number, number, number][]>([]);
  const [jointIds, setJointIds] = useState<number[]>([]);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [frameAgeMs, setFrameAgeMs] = useState<number | null>(null);
  const client = useRef<InstanceType<typeof LiveClient> | null>(null);

  useEffect(() => {
    setLatest(null);
    setAngles([]);
    setPose([]);
    setEvents([]);
    setDetail("");
    setPublisherOnline(null);
    if (!patientId) return;
    const c = new LiveClient({
      role: "subscriber",
      client: "dashboard",
      getTicket: () => getLiveTicket(patientId),
      on: {
        status: (s: LiveStatus, why?: string) => {
          setStatus(s);
          if (why) setDetail(why);
        },
        level: (l: number) => setLevel(l),
        presence: (online: boolean) => setPublisherOnline(online),
        stats: (s: {
          level: number;
          publisher_online: boolean;
          frame_age_p50_ms?: number | null;
          rtt_ms?: number | null;
        }) => {
          setLevel(s.level);
          setPublisherOnline(s.publisher_online);
          setFrameAgeMs(
            s.frame_age_p50_ms == null
              ? null
              : Math.round(s.frame_age_p50_ms + (s.rtt_ms ?? 0) / 2),
          );
        },
        frame: (f: LiveFrame) => {
          setLatest(f);
          if (f.joint_angle == null) return;
          const angle = f.joint_angle;
          setAngles((prev) => [...prev, { t: f.timestamp, angle }].slice(-MAX_POINTS));
        },
        pose: (landmarks: [number, number, number][]) => setPose(landmarks),
        event: (e: LiveEvent) => {
          if (e.name === "session_start") {
            setAngles([]);
            setEvents([]);
            if (e.data?.joint_ids) setJointIds(e.data.joint_ids);
          }
          setEvents((prev) => [e, ...prev].slice(0, 30));
        },
      },
    });
    client.current = c;
    c.start();
    return () => {
      c.stop();
      client.current = null;
    };
  }, [patientId]);

  return {
    status,
    detail,
    level,
    publisherOnline,
    latest,
    angles,
    pose,
    jointIds,
    events,
    frameAgeMs,
  };
}
