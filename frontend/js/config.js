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
    USER_PREDICT: {
        BASE: '/api/user-predict',
        LOCATIONS: '/api/user-predict/locations',
        TARGETS: '/api/user-predict/targets',
        INDICATORS: '/api/user-predict/indicators',
        TRAIN: '/api/user-predict/train',
        FORECAST: '/api/user-predict/forecast',
        SENSITIVITY: '/api/user-predict/sensitivity'
    },
    // 经济服务统一挂在 /api/economy 前缀下，这里只保存相对子路径，
    // 由 getEconomyUrl() 拼接，避免出现 /api/economy/api/xxx 的双重前缀。
    ECONOMY: {
        BASE: '/api/economy',
        COUNTRIES: '/countries',
        COUNTRY_INDICATORS: '/country-indicators',
        TREND: '/trend',
        SUMMARY: '/summary',
        FORECAST: '/forecast',
        INDICATORS: '/indicators'
    },
    TILES: {
        BASE: '/tiles/cog/tiles'
    },
    THREE_D: {
        DATA: '/api/3d/data'
    },
    AUTH: {
        LOGIN: '/api/v1/auth/login',
        REGISTER: '/api/v1/auth/register',
        CAPTCHA_REGISTER: '/api/v1/auth/register/captcha',
        RESET_PASSWORD_CAPTCHA: '/api/v1/auth/reset-password/captcha',
        RESET_PASSWORD: '/api/v1/auth/reset-password',
        CHANGE_PASSWORD: '/api/v1/auth/change-password',
        UPGRADE_ADMIN: '/api/v1/auth/upgrade-admin',
        REFRESH_TOKEN: '/api/v1/auth/token/refresh',
        LOGOUT: '/api/v1/auth/logout',
        ME: '/api/v1/auth/me',
        UPDATE_USERNAME: '/api/v1/auth/profile/username'
    },
    // 账号级收藏与意见反馈（与小程序共用同一套数据）
    USER_CONTENT: {
        FAVORITES: '/api/v1/favorites',
        FAVORITE_TOGGLE: '/api/v1/favorites/toggle',
        FEEDBACK: '/api/v1/feedback',
        MY_FEEDBACK: '/api/v1/feedback/mine'
    },
    ADMIN: {
        USER_LIST: '/api/v1/admin/user/list',
        USER_CREDIT: '/api/v1/admin/user/credit',
        USER_STATUS: '/api/v1/admin/user/status'
    },
    COMMUNITY: {
        POSTS: '/api/v1/community/posts',
        POST: (id) => `/api/v1/community/posts/${id}`,
        POST_COMMENTS: (postId) => `/api/v1/community/comments/${postId}`,
        CREATE_COMMENT: '/api/v1/community/comments',
        LIKE: '/api/v1/community/like',
        BOOKMARK: '/api/v1/community/bookmark',
        MY_BOOKMARKS: '/api/v1/community/bookmarks',
        REPORT: '/api/v1/community/reports',
        JURY_VOTE: (reportId) => `/api/v1/community/reports/${reportId}/vote`,
        NOTIFICATIONS: '/api/v1/community/notifications',
        NOTIFICATION_READ: (id) => `/api/v1/community/notifications/${id}/read`,
        NOTIFICATION_READ_ALL: '/api/v1/community/notifications/read-all',
        MY_PROFILE: '/api/v1/community/users/me',
        MY_REPUTATION_LOG: '/api/v1/community/users/me/reputation-log',
        MY_BLOCKED: '/api/v1/community/users/me/blocked',
        BLOCK_USER: '/api/v1/community/users/block',
        MY_POSTS: '/api/v1/community/posts/my',
        UPLOAD_IMAGE: '/api/v1/community/upload-image',
        JURY_APPLY: '/api/v1/community/jury/apply',
        JURY_MY_APPLICATION: '/api/v1/community/jury/applications/me',
    },
    ADMIN_COMMUNITY: {
        REPORTS: '/api/v1/admin/community/reports',
        REPORT: (id) => `/api/v1/admin/community/reports/${id}`,
        RESOLVE_REPORT: (id) => `/api/v1/admin/community/reports/${id}/resolve`,
        DELETE_POST: (id) => `/api/v1/admin/community/posts/${id}`,
        UPDATE_POST_STATUS: (id) => `/api/v1/admin/community/posts/${id}/status`,
        DELETE_COMMENT: (id) => `/api/v1/admin/community/comments/${id}`,
        UPDATE_COMMENT_STATUS: (id) => `/api/v1/admin/community/comments/${id}/status`,
        ADJUST_REPUTATION: (uid) => `/api/v1/admin/community/users/${uid}/reputation`,
        TOGGLE_JURY: (uid) => `/api/v1/admin/community/users/${uid}/jury`,
        BAN_USER: (uid) => `/api/v1/admin/community/users/${uid}/ban`,
        CONFIGS: '/api/v1/admin/community/configs',
        CONFIG: (key) => `/api/v1/admin/community/configs/${key}`,
        AUDIT_LOGS: '/api/v1/admin/community/audit-logs',
        AUTO_RECOVERY: '/api/v1/admin/community/reputation/auto-recovery',
        JURY_APPLICATIONS: '/api/v1/admin/community/jury/applications',
        JURY_APPLICATION_REVIEW: (id) => `/api/v1/admin/community/jury/applications/${id}/review`,
    },
    ANALYTICS: {
        SUMMARY: '/api/v1/analytics/summary',
        TOP_PAGES: '/api/v1/analytics/top-pages',
        TOP_IPS: '/api/v1/analytics/top-ips',
        RECENT: '/api/v1/analytics/recent',
        REALTIME: '/api/v1/analytics/realtime',
        WS: '/api/v1/analytics/ws'
    },
    AI: {
        CHAT: '/api/v1/ai/chat',
        CONFIG: '/api/v1/ai/config',
        HEALTH: '/api/v1/ai/health',
        CLEAR_HISTORY: '/api/v1/ai/history'
    },
    DOWNLOAD: {
        IMAGE: '/api/v1/download/image',
        PDF: '/api/v1/download/pdf',
        ADMIN_LOGS: '/api/v1/admin/downloads',
        ADMIN_STATS: '/api/v1/admin/downloads/stats'
    },
    WEATHER: {
        ALL: '/api/weather/all'
    },
    LAB: {
        PROVINCES: '/api/lab/provinces',
        INDICATORS: '/api/lab/indicators',
        TIMEMACHINE: '/api/lab/timemachine',
        SNAPSHOT: '/api/lab/snapshot',
        PROFILE: (code) => `/api/lab/profile/${code}`,
        FORECAST_PARAMS: '/api/lab/forecast/params',
        FORECAST_PRESETS: '/api/lab/forecast/presets',
        FORECAST_RUN: '/api/lab/forecast/run',
        FORECAST_VALIDATE: '/api/lab/forecast/validate',
        EXPLAIN_PROVINCE: '/api/lab/explain/province',
        EXPLAIN_GLOBAL: '/api/lab/explain/global',
        AGE_META: '/api/lab/age/meta',
        AGE_SERIES: '/api/lab/age/series',
        AGE_SNAPSHOT: '/api/lab/age/snapshot',
        ANOMALY_META: '/api/lab/anomaly/meta',
        ANOMALY_RANKING: '/api/lab/anomaly/ranking',
        ANOMALY_NATIONAL: '/api/lab/anomaly/national',
        ANOMALY_PROVINCE: (code) => `/api/lab/anomaly/province/${code}`,
        DETECTIVE_HEALTH: '/api/lab/detective/health',
        DETECTIVE_FACTS: '/api/lab/detective/facts',
        DETECTIVE_ASK: '/api/lab/detective/ask',
        SIGNAL_META: '/api/lab/signal/meta',
        SIGNAL_NATIONAL: '/api/lab/signal/national',
        SIGNAL_RANKING: '/api/lab/signal/ranking',
        SIGNAL_PROVINCE: (code) => `/api/lab/signal/province/${code}`
    },
    GEO: {
        REVERSE_GEOCODE: '/api/geo/reverse-geocode',
        IP_LOCATE: '/api/geo/ip-locate',
        COUNTRIES: '/api/geo/countries',
        COUNTRY_CITIES: '/api/geo/country-cities',
        CITY_WEATHER: '/api/geo/city-weather',
        COUNTRY_WEATHER: '/api/geo/country-weather'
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

function getGeoUrl(endpoint) {
    return API.BASE + (API.GEO[endpoint] || '');
}