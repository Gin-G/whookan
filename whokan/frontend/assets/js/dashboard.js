// assets/js/dashboard.js

/**
 * Dashboard page functionality for WhoKan
 */

// Initialize dashboard data
async function initDashboard() {
    // Check authentication
    if (!requireAuth()) return;
    
    try {
        // Always fresh: others change the helped count
        const currentUser = await api.getCurrentUser();
        sessionStorage.setItem('currentUser', JSON.stringify(currentUser));
        
        // Update dashboard metrics
        document.getElementById('skills-count').textContent = currentUser.skills.length;
        document.getElementById('helped-count').textContent = currentUser.helped_count;
        document.getElementById('user-rank').textContent = currentUser.rank;
        
        // Render skills
        renderDashboardSkills(currentUser.skills);
        
        // Fetch and render help requests
        document.getElementById('my-requests-section').addEventListener('click', handleRequestAction);
        document.getElementById('help-requests-list').addEventListener('click', handleRequestAction);
        document.getElementById('more-help-requests').addEventListener('click', async () => {
            requestsShown += REQUESTS_PAGE;
            await refreshHelpRequests(currentUser);
        });
        await refreshHelpRequests(currentUser);
    } catch (error) {
        console.error('Error initializing dashboard:', error);
        if (error.message === 'Unauthorized') {
            window.location.href = '/login.html';
        }
    }
}

// Render skills list for dashboard
function renderDashboardSkills(skills) {
    const skillsList = document.getElementById('dashboard-skills-list');
    const loadingIndicator = document.getElementById('skills-loading');
    
    if (loadingIndicator) {
        loadingIndicator.classList.add('hidden');
    }
    
    if (!skillsList) return;
    
    skillsList.innerHTML = '';
    
    if (!skills || skills.length === 0) {
        skillsList.innerHTML = '<p class="text-gray-500 text-center py-4">No skills added yet. <a href="profile.html" class="text-indigo-600 hover:text-indigo-500">Add some skills</a> to your profile.</p>';
        return;
    }
    
    skills.forEach(skill => {
        const forumUrl = `/forum.html?skill_id=${encodeURIComponent(skill.id)}&skill_name=${encodeURIComponent(skill.name)}`;
        const chatUrl = `/chat.html?skill_id=${encodeURIComponent(skill.id)}&skill_name=${encodeURIComponent(skill.name)}`;
        const skillElement = document.createElement('div');
        skillElement.className = 'bg-blue-100 px-3 py-1 rounded-full flex items-center mb-2 mr-2 inline-flex gap-1';
        skillElement.innerHTML = `
            <span class="text-blue-800 text-sm">${escapeHtml(skill.name)}</span>
            ${skill.endorsements ? `<span class="text-xs text-blue-800" title="Endorsed by ${skill.endorsements}">👍 ${skill.endorsements}</span>` : ''}
            <a href="${forumUrl}" title="Forum" class="ml-1 text-blue-500 hover:text-blue-700 text-xs">📋</a>
            <a href="${chatUrl}" title="Chat" class="text-blue-500 hover:text-blue-700 text-xs">💬</a>
        `;
        skillsList.appendChild(skillElement);
    });
}

// What a button does, and what it asks first
const REQUEST_ACTIONS = {
    offer: { label: 'I can help' },
    withdraw: { label: "I can't help after all", quiet: true },
    cancel: { label: 'Cancel request', quiet: true, question: 'Cancel this help request?' },
    confirm: { label: 'They helped me', question: 'Confirm that you got the help you needed? This credits your helper.' },
};

// One help request, as the current user sees it
function renderRequest(request, currentUser) {
    const mine = request.requester_id === currentUser.id;
    let detail;
    let actions;
    if (mine && request.status === 'in_progress') {
        detail = `${request.helper_name} is helping you`;
        actions = ['confirm', 'cancel'];
    } else if (mine) {
        detail = request.addressed_to_id ? `Waiting for ${request.addressed_to_name}` : 'Waiting for someone to offer';
        actions = ['cancel'];
    } else if (request.helper_id === currentUser.id) {
        detail = `You're helping ${request.requester_name}. They'll confirm when it's done.`;
        actions = ['withdraw'];
    } else {
        detail = `Requested by ${request.requester_name}${request.addressed_to_id ? ', who asked you directly' : ''}`;
        actions = ['offer'];
    }

    const item = document.createElement('li');
    item.className = 'py-4 flex items-center animate-fadeIn';
    item.innerHTML = `
        <div class="ml-3 flex-1 min-w-0">
            <p class="text-sm font-medium text-gray-900">${escapeHtml(request.skill_name)}</p>
            <p class="text-sm text-gray-500 break-words">${escapeHtml(request.description)}</p>
            <p class="text-sm text-gray-500">${escapeHtml(detail)} · ${formatDate(request.created_at)}</p>
        </div>
        <div class="ml-4 flex flex-wrap justify-end gap-2">
            ${actions.map(action => `
                <button type="button" data-request-id="${escapeHtml(request.id)}" data-action="${action}" class="inline-flex items-center px-3 py-1.5 border text-xs font-medium rounded-full shadow-sm focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 ${REQUEST_ACTIONS[action].quiet ? 'border-gray-300 text-gray-700 bg-white hover:bg-gray-50' : 'border-transparent text-white bg-indigo-600 hover:bg-indigo-700'}">
                    ${REQUEST_ACTIONS[action].label}
                </button>`).join('')}
        </div>
    `;
    return item;
}

const REQUESTS_PAGE = 20;
let requestsShown = REQUESTS_PAGE;

// Every open request up to the number shown, a page at a time
async function loadOpenRequests() {
    const requests = [];
    while (requests.length < requestsShown) {
        const page = await api.getHelpRequests(REQUESTS_PAGE, requests.length);
        requests.push(...page);
        if (page.length < REQUESTS_PAGE) break;
    }
    return requests;
}

// Load both lists of help requests
async function refreshHelpRequests(currentUser) {
    const list = document.getElementById('help-requests-list');
    const loading = document.getElementById('help-requests-loading');
    const none = document.getElementById('no-help-requests');
    const mySection = document.getElementById('my-requests-section');

    try {
        const [requests, mine] = await Promise.all([loadOpenRequests(), api.getMyHelpRequests()]);
        list.replaceChildren(...requests.map(request => renderRequest(request, currentUser)));
        none.classList.toggle('hidden', requests.length > 0);
        document.getElementById('more-help-requests').classList.toggle('hidden', requests.length < requestsShown);
        document.getElementById('my-requests-list')
            .replaceChildren(...mine.map(request => renderRequest(request, currentUser)));
        mySection.classList.toggle('hidden', mine.length === 0);
    } catch (error) {
        console.error('Error fetching help requests:', error);
        list.innerHTML = '<li class="text-center py-4 text-red-500">Error loading help requests. Please try again later.</li>';
    } finally {
        loading.classList.add('hidden');
    }
}

// Handle a click on any request's button
async function handleRequestAction(event) {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const { requestId, action } = button.dataset;
    const { question } = REQUEST_ACTIONS[action];
    if (question && !confirm(question)) return;

    button.disabled = true;
    try {
        await api.updateHelpRequest(requestId, action);
    } catch (error) {
        alert(error.message || 'Something went wrong. Please try again later.');
    }
    await refreshHelpRequests(getCurrentUser());
}

// Initialize the dashboard page
document.addEventListener('DOMContentLoaded', initDashboard);
