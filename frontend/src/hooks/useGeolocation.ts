import { useCallback, useEffect, useRef, useState } from "react";

export type GeoStatus =
  | "idle"
  | "locating"
  | "granted"
  | "denied"
  | "unavailable"
  | "unsupported";

export interface GeoCoords {
  latitude: number;
  longitude: number;
  accuracy: number;
  timestamp: number;
}

export function useGeolocation() {
  const [status, setStatus] = useState<GeoStatus>(() =>
    typeof navigator !== "undefined" && "geolocation" in navigator ? "idle" : "unsupported",
  );
  const [coords, setCoords] = useState<GeoCoords | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [watching, setWatching] = useState(false);
  const watchIdRef = useRef<number | null>(null);

  const handleSuccess = useCallback(
    (pos: GeolocationPosition, onLocated?: (c: GeoCoords) => void) => {
      const next: GeoCoords = {
        latitude: pos.coords.latitude,
        longitude: pos.coords.longitude,
        accuracy: Math.round(pos.coords.accuracy),
        timestamp: pos.timestamp,
      };
      setCoords(next);
      setStatus("granted");
      setErrorMessage(null);
      if (onLocated) {
        onLocated(next);
      }
    },
    [],
  );

  const handleError = useCallback((err: GeolocationPositionError) => {
    if (err.code === err.PERMISSION_DENIED) {
      setStatus("denied");
      setErrorMessage(
        "Location access was denied. Select any Bengaluru locality or enter a landmark manually below.",
      );
      setWatching(false);
    } else if (err.code === err.POSITION_UNAVAILABLE) {
      setStatus("unavailable");
      setErrorMessage(
        "GPS position is currently unavailable. Please choose a Bengaluru locality manually.",
      );
    } else {
      setStatus("unavailable");
      setErrorMessage(
        "Location request timed out. Check GPS signal or search by Bengaluru locality.",
      );
    }
  }, []);

  /**
   * Explicitly requests user location ONLY upon user click (never silently on load).
   */
  const requestLocation = useCallback(
    (onLocated?: (c: GeoCoords) => void) => {
      if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
        setStatus("unsupported");
        setErrorMessage("Your browser does not support Geolocation.");
        return;
      }
      setStatus("locating");
      setErrorMessage(null);
      navigator.geolocation.getCurrentPosition(
        (pos) => handleSuccess(pos, onLocated),
        handleError,
        {
          enableHighAccuracy: true,
          timeout: 12000,
          maximumAge: 30000,
        },
      );
    },
    [handleError, handleSuccess],
  );

  const toggleWatch = useCallback(
    (enable?: boolean) => {
      const nextWatch = enable !== undefined ? enable : !watching;
      if (!nextWatch) {
        if (watchIdRef.current !== null && "geolocation" in navigator) {
          navigator.geolocation.clearWatch(watchIdRef.current);
          watchIdRef.current = null;
        }
        setWatching(false);
        return;
      }

      if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
        setStatus("unsupported");
        return;
      }
      setWatching(true);
      watchIdRef.current = navigator.geolocation.watchPosition(
        (pos) => handleSuccess(pos),
        handleError,
        {
          enableHighAccuracy: true,
          timeout: 15000,
          maximumAge: 10000,
        },
      );
    },
    [handleError, handleSuccess, watching],
  );

  useEffect(() => {
    return () => {
      if (watchIdRef.current !== null && typeof navigator !== "undefined" && "geolocation" in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current);
      }
    };
  }, []);

  return {
    status,
    coords,
    errorMessage,
    watching,
    requestLocation,
    toggleWatch,
  };
}
