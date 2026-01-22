/**
 * Map utilities for GTFS Feed Comparison
 * Uses Leaflet.js for map visualization
 */

// Default map center (Vancouver, BC)
const DEFAULT_CENTER = [49.2827, -123.1207];
const DEFAULT_ZOOM = 11;

// Color schemes
const COLORS = {
    route2024: '#3388ff',
    route2025: '#33cc33',
    stopAdded: { fill: '#33cc33', stroke: '#228822' },
    stopRemoved: { fill: '#ff4444', stroke: '#cc2222' },
    stopRelocated: { fill: '#ff9900', stroke: '#cc7700' },
    stopRenamed: { fill: '#3388ff', stroke: '#2266cc' }
};

/**
 * Initialize a Leaflet map
 * @param {string} elementId - The ID of the map container element
 * @param {Object} options - Map options (center, zoom)
 * @returns {L.Map} The Leaflet map instance
 */
function initMap(elementId, options = {}) {
    const center = options.center || DEFAULT_CENTER;
    const zoom = options.zoom || DEFAULT_ZOOM;

    const map = L.map(elementId).setView(center, zoom);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);

    return map;
}

/**
 * Add route shapes to the map
 * @param {L.Map} map - The Leaflet map instance
 * @param {Object} geojson - GeoJSON FeatureCollection
 * @returns {L.GeoJSON} The GeoJSON layer
 */
function addRouteShapes(map, geojson) {
    const geoLayer = L.geoJSON(geojson, {
        style: function(feature) {
            return {
                color: feature.properties.color || COLORS.route2024,
                weight: 4,
                opacity: 0.7
            };
        },
        onEachFeature: function(feature, layer) {
            layer.bindPopup('Year: ' + feature.properties.year);
        }
    }).addTo(map);

    return geoLayer;
}

/**
 * Add a stop marker to the map
 * @param {L.Map|L.LayerGroup} target - Map or layer group to add marker to
 * @param {Object} stop - Stop data with lat, lon, name
 * @param {string} status - Stop status (added, removed, relocated, renamed)
 * @returns {L.CircleMarker} The marker
 */
function addStopMarker(target, stop, status) {
    const colors = COLORS['stop' + status.charAt(0).toUpperCase() + status.slice(1)] || COLORS.stopAdded;

    const marker = L.circleMarker([stop.lat, stop.lon], {
        radius: 8,
        fillColor: colors.fill,
        color: colors.stroke,
        weight: 2,
        opacity: 1,
        fillOpacity: 0.8
    });

    marker.bindPopup('<strong>' + stop.name + '</strong><br><em>Status: ' + status + '</em>');
    marker.addTo(target);

    return marker;
}

/**
 * Fetch route shapes from the API
 * @param {string} routeId - The route ID
 * @returns {Promise<Object>} GeoJSON data
 */
async function fetchRouteShapes(routeId) {
    const response = await fetch('/api/shapes/' + encodeURIComponent(routeId));
    return response.json();
}

/**
 * Fetch route detail from the API
 * @param {string} routeId - The route ID
 * @returns {Promise<Object>} Route detail data
 */
async function fetchRouteDetail(routeId) {
    const response = await fetch('/api/routes/' + encodeURIComponent(routeId));
    return response.json();
}
