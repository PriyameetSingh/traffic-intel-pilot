export const CROSSING_SCHEMA_VERSION = 'iitk-crossing-geometry-v1';
export const CROSSING_REPLAY_ID = 'iitk-gate';

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function validateCoordinate(value, path, errors) {
  if (!Array.isArray(value) || value.length !== 2) {
    errors.push(`${path} must be a [longitude, latitude] pair`);
    return false;
  }
  const [lon, lat] = value;
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) {
    errors.push(`${path} coordinates must be finite numbers`);
    return false;
  }
  if (lon < -180 || lon > 180) errors.push(`${path}[0] longitude must be between -180 and 180`);
  if (lat < -90 || lat > 90) errors.push(`${path}[1] latitude must be between -90 and 90`);
  return true;
}

function validateLabel(value, path, errors) {
  if (typeof value !== 'string' || !value.trim()) errors.push(`${path} must be a non-empty string`);
}

/**
 * Validate a complete persisted crossing configuration without changing it.
 * The default retains the original IITK API; each other site passes its own id.
 */
export function validateCrossingGeometry(value, { replayId = CROSSING_REPLAY_ID } = {}) {
  const errors = [];
  if (!isObject(value)) return { ok: false, errors: ['geometry must be an object'] };

  if (value.schema_version !== CROSSING_SCHEMA_VERSION) {
    errors.push(`schema_version must be ${CROSSING_SCHEMA_VERSION}`);
  }
  if (value.replay_id !== replayId) errors.push(`replay_id must be ${replayId}`);
  validateLabel(value.camera, 'camera', errors);
  if (value.review_status !== 'operator_drawn_unsurveyed') {
    errors.push('review_status must be operator_drawn_unsurveyed');
  }
  if (typeof value.updated_at !== 'string'
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value.updated_at)
    || !Number.isFinite(Date.parse(value.updated_at))) {
    errors.push('updated_at must be a valid ISO timestamp');
  }

  if (!isObject(value.zone)) {
    errors.push('zone must be an object');
  } else {
    validateLabel(value.zone.label, 'zone.label', errors);
    if (!Array.isArray(value.zone.coordinates)) {
      errors.push('zone.coordinates must be an array');
    } else {
      if (value.zone.coordinates.length < 3 || value.zone.coordinates.length > 32) {
        errors.push('zone.coordinates must contain 3 to 32 vertices');
      }
      value.zone.coordinates.forEach((coordinate, index) => {
        validateCoordinate(coordinate, `zone.coordinates[${index}]`, errors);
      });
    }
  }

  if (value.midpoint !== null) {
    if (!isObject(value.midpoint)) {
      errors.push('midpoint must be null or an object with start and end coordinates');
    } else {
      const startValid = validateCoordinate(value.midpoint.start, 'midpoint.start', errors);
      const endValid = validateCoordinate(value.midpoint.end, 'midpoint.end', errors);
      if (startValid && endValid && value.midpoint.start[0] === value.midpoint.end[0]
        && value.midpoint.start[1] === value.midpoint.end[1]) {
        errors.push('midpoint start and end must be different');
      }
    }
  }

  if (!isObject(value.direction_labels)) {
    errors.push('direction_labels must be an object');
  } else {
    validateLabel(value.direction_labels.positive, 'direction_labels.positive', errors);
    validateLabel(value.direction_labels.negative, 'direction_labels.negative', errors);
  }

  if (!isObject(value.provenance) || value.provenance.source !== '3d_operator_drawing') {
    errors.push('provenance.source must be 3d_operator_drawing');
  }

  return { ok: errors.length === 0, errors };
}
