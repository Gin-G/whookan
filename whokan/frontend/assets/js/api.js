// assets/js/api.js

/**
 * API Service for WhoKan frontend
 * Handles all communication with the backend API
 */

class ApiService {
    constructor(baseUrl = '{{API_URL}}') {  // Changed to relative path
        this.baseUrl = baseUrl;
        this.token = localStorage.getItem('token');
    }

    /**
     * Set the authentication token
     * @param {string} token - JWT token
     */
    setToken(token) {
        this.token = token;
        localStorage.setItem('token', token);
    }

    /**
     * Clear the authentication token
     */
    clearToken() {
        this.token = null;
        localStorage.removeItem('token');
    }

    /**
     * Get authorization headers for API requests
     * @returns {Object} Headers with Authorization
     */
    getHeaders() {
        const headers = {
            'Content-Type': 'application/json'
        };

        if (this.token) {
            headers['Authorization'] = `Bearer ${this.token}`;
        }

        return headers;
    }

    /**
     * Build full URL ensuring correct protocol
     * @param {string} endpoint - API endpoint
     * @returns {string} Full URL with correct protocol
     */
    buildUrl(endpoint) {
        // Always use relative paths to inherit the current protocol (HTTPS)
        if (this.baseUrl.startsWith('/')) {
            return `${this.baseUrl}${endpoint}`;
        }
        // Fallback for absolute URLs
        if (this.baseUrl.startsWith('http')) {
            return `${this.baseUrl}${endpoint}`;
        }
        // For relative paths, use current origin (maintains HTTPS)
        return `${window.location.origin}${this.baseUrl}${endpoint}`;
    }

    /**
     * Make a request to the API
     * @param {string} endpoint - API endpoint
     * @param {string} method - HTTP method
     * @param {Object} data - Request data
     * @returns {Promise} API response
     */
    async request(endpoint, method = 'GET', data = null) {
        const url = this.buildUrl(endpoint);
        
        const options = {
            method,
            headers: this.getHeaders(),
        };

        if (data && method !== 'GET') {
            options.body = JSON.stringify(data);
        }

        try {
            const response = await fetch(url, options);
            
            // Handle unauthorized responses
            if (response.status === 401) {
                this.clearToken();
                window.location.href = '/login.html';
                throw new Error('Unauthorized');
            }
            
            if (!response.ok) {
                const errorData = await response.json().catch(() => ({}));
                if (errorData.detail === 'This account has been suspended') {
                    this.clearToken();
                    window.location.href = '/login.html';
                }
                // Validation errors come as a list
                const detail = Array.isArray(errorData.detail) ? errorData.detail[0].msg.replace(/^Value error, /, '') : errorData.detail;
                throw new Error(detail || 'API request failed');
            }
            
            return response.status === 204 ? null : await response.json();
        } catch (error) {
            console.error('API Error:', error);
            throw error;
        }
    }

    /**
     * Login user and get access token
     * @param {string} email - User email
     * @param {string} password - User password
     * @returns {Promise} API response with token
     */
    async login(email, password) {
        const formData = new FormData();
        formData.append('username', email);
        formData.append('password', password);
        
        const url = this.buildUrl('/auth/login');
        const response = await fetch(url, {
            method: 'POST',
            body: formData
        });
        
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(errorData.detail || 'Login failed');
        }
        
        const data = await response.json();
        this.setToken(data.access_token);
        return data;
    }

    /**
     * Register a new user
     * @param {Object} userData - User registration data
     * @returns {Promise} API response with user data
     */
    async register(userData) {
        return this.request('/users/', 'POST', userData);
    }

    /** Ask for an email with a link for choosing a new password */
    async forgotPassword(email) {
        return this.request('/auth/forgot', 'POST', { email });
    }

    async resetPassword(token, password) {
        return this.request('/auth/reset', 'POST', { token, password });
    }

    async confirmEmail(token) {
        return this.request('/auth/confirm', 'POST', { token });
    }

    async sendConfirmation() {
        return this.request('/users/me/confirmation', 'POST');
    }

    /**
     * Get current user profile
     * @returns {Promise} API response with user data
     */
    async getCurrentUser() {
        return this.request('/users/me');
    }

    /**
     * Update current user profile
     * @param {Object} userData - User update data
     * @returns {Promise} API response with updated user data
     */
    async updateProfile(userData) {
        return this.request('/users/me', 'PUT', userData);
    }

    /**
     * Add a skill to user profile
     * @param {Object} skillData - Skill data
     * @returns {Promise} API response with updated user data
     */
    async addSkill(skillData) {
        return this.request('/users/me/skills', 'POST', skillData);
    }

    /**
     * Add multiple skills to user profile
     * @param {string} skillsText - Raw text with skills
     * @param {string} format - Format of the skills text (newline or csv)
     * @returns {Promise} API response with updated user data
     */
    async addSkillsBulk(skillsText, format = 'newline') {
        return this.request('/users/me/skills/bulk', 'POST', {
            skills: skillsText,
            format
        });
    }

    /**
     * Remove a skill from user profile
     * @param {string} skillId - ID of the skill to remove
     * @returns {Promise} API response with updated user data
     */
    async removeSkill(skillId) {
        return this.request(`/users/me/skills/${skillId}`, 'DELETE');
    }

    /**
     * Search users by skill, a page at a time
     * @param {string} skillTerm - Skill search term; empty finds everyone
     * @returns {Promise} API response with users data
     */
    async searchUsers(skillTerm, limit = 50, offset = 0) {
        return this.request(`/users/?skill=${encodeURIComponent(skillTerm)}&limit=${limit}&offset=${offset}`);
    }

    /**
     * Vouch for someone's skill, or take it back
     * @returns {Promise} endorsed (by the current user) and endorsements (count)
     */
    async toggleEndorsement(userId, skillId) {
        return this.request(`/users/${userId}/skills/${skillId}/endorse`, 'POST');
    }

    async getNotifications() {
        return this.request('/notifications');
    }

    async markNotificationsRead() {
        return this.request('/notifications/read', 'POST');
    }

    /**
     * Delete the current user's account
     * @param {string} password - Current password, to be sure
     */
    async deleteAccount(password) {
        return this.request('/users/me/delete', 'POST', { password });
    }

    /**
     * Create a help request
     * @param {Object} requestData - Request data
     * @returns {Promise} API response with request data
     */
    async createHelpRequest(requestData) {
        return this.request('/help-requests', 'POST', requestData);
    }

    /**
     * Get open help requests, a page at a time
     * @returns {Promise} API response with requests data
     */
    async getHelpRequests(limit = 50, offset = 0) {
        return this.request(`/help-requests?limit=${limit}&offset=${offset}`);
    }

    /**
     * Get unfinished requests the current user made or is helping with
     * @returns {Promise} API response with requests data
     */
    async getMyHelpRequests() {
        return this.request('/help-requests/mine');
    }

    /**
     * Move a help request along
     * @param {string} requestId - Help request ID
     * @param {string} action - offer, withdraw, cancel or confirm
     * @returns {Promise} API response with the updated request
     */
    async updateHelpRequest(requestId, action) {
        return this.request(`/help-requests/${requestId}/${action}`, 'POST');
    }

    // -----------------------------------------------------------------------
    // Forum
    // -----------------------------------------------------------------------

    async getForumInfo(skillId) {
        return this.request(`/skills/${skillId}/forum/info`);
    }

    async getForumPosts(skillId, limit = 50, offset = 0) {
        return this.request(`/skills/${skillId}/forum?limit=${limit}&offset=${offset}`);
    }

    async createForumPost(skillId, postData) {
        return this.request(`/skills/${skillId}/forum`, 'POST', postData);
    }

    async getForumPost(skillId, postId) {
        return this.request(`/skills/${skillId}/forum/${postId}`);
    }

    async addForumComment(skillId, postId, commentData) {
        return this.request(`/skills/${skillId}/forum/${postId}/comments`, 'POST', commentData);
    }

    async editForumPost(skillId, postId, postData) {
        return this.request(`/skills/${skillId}/forum/${postId}`, 'PUT', postData);
    }

    async deleteForumPost(skillId, postId) {
        return this.request(`/skills/${skillId}/forum/${postId}`, 'DELETE');
    }

    async editForumComment(skillId, postId, commentId, commentData) {
        return this.request(`/skills/${skillId}/forum/${postId}/comments/${commentId}`, 'PUT', commentData);
    }

    async deleteForumComment(skillId, postId, commentId) {
        return this.request(`/skills/${skillId}/forum/${postId}/comments/${commentId}`, 'DELETE');
    }

    async voteForumPost(skillId, postId) {
        return this.request(`/skills/${skillId}/forum/${postId}/vote`, 'POST');
    }

    // -----------------------------------------------------------------------
    // Chat history (REST)
    // -----------------------------------------------------------------------

    async getChatHistory(skillId, offset = 0) {
        return this.request(`/skills/${skillId}/chat/history?offset=${offset}`);
    }

    async editChatMessage(skillId, messageId, content) {
        return this.request(`/skills/${skillId}/chat/${messageId}`, 'PUT', { content });
    }

    async deleteChatMessage(skillId, messageId) {
        return this.request(`/skills/${skillId}/chat/${messageId}`, 'DELETE');
    }

    // -----------------------------------------------------------------------
    // Admin
    // -----------------------------------------------------------------------

    async adminUsers(search, limit = 50, offset = 0) {
        return this.request(`/admin/users?search=${encodeURIComponent(search)}&limit=${limit}&offset=${offset}`);
    }

    async adminUpdateUser(userId, changes) {
        return this.request(`/admin/users/${userId}`, 'PATCH', changes);
    }

    async adminDeleteUser(userId) {
        return this.request(`/admin/users/${userId}`, 'DELETE');
    }

    async adminSkills() {
        return this.request('/admin/skills');
    }

    async adminMergeSkill(skillId, into) {
        return this.request(`/admin/skills/${skillId}/merge`, 'POST', { into });
    }

    async adminContent() {
        return this.request('/admin/content');
    }

    async adminDeleteContent(path) {
        return this.request(`/skills/${path}`, 'DELETE');
    }
}

// Export the API service
const api = new ApiService();
