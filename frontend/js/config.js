const API = {
    BASE: '',
    POPULATION: {
        BASE: '/api/population',
        LOCATIONS: '/api/locations',
        RANKING: '/api/ranking',
        ATTRIBUTE_SERIES: '/api/attribute-series',
        INDICATORS: '/api/indicators',
        GLOBE_DATA: '/api/globe-data'
    },
    PREDICT: {
        BASE: '/api/predict',
        TRAIN: '/api/train',
        PREDICT_POP: '/api/predict',
        SHAP: '/api/shap',
        COUNTRIES: '/api/countries'
    },
    ECONOMY: {
        BASE: '/api/economy',
        COUNTRIES: '/api/countries',
        TREND: '/api/trend',
        SUMMARY: '/api/summary',
        FORECAST: '/api/forecast',
        INDICATORS: '/api/indicators'
    },
    TILES: {
        BASE: '/tiles/cog/tiles'
    },
    THREE_D: {
        DATA: '/api/3d/data'
    }
};

function getUrl(service, endpoint) {
    if (typeof API[service] === 'string') {
        return API.BASE + API[service] + (endpoint || '');
    }
    return API.BASE + (API[service] && API[service][endpoint] || '');
}

function getPopulationUrl(endpoint) {
    return API.BASE + (API.POPULATION[endpoint] || API.POPULATION.BASE);
}

function getPredictUrl(endpoint) {
    return API.BASE + (API.PREDICT[endpoint] || API.PREDICT.BASE);
}

function getEconomyUrl(endpoint) {
    return API.BASE + '/api/economy' + (API.ECONOMY[endpoint] || '');
}

function getTileUrl(z, x, y, country) {
    return `${API.BASE}${API.TILES.BASE}/${z}/${x}/${y}?country=${country}&colormap_name=viridis&rescale=0,800`;
}

function getThreeDUrl() {
    return API.BASE + API.THREE_D.DATA;
}