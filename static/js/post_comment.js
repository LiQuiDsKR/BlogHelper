const API_BASE = '/api';

const blogUrlInput = document.getElementById('blogUrl');
const commentCountInput = document.getElementById('commentCount');
const analyzeBtn = document.getElementById('analyzeBtn');
const loading = document.getElementById('loading');
const errorEl = document.getElementById('error');
const contextPanel = document.getElementById('contextPanel');
const postTitleEl = document.getElementById('postTitle');
const postContentEl = document.getElementById('postContent');
const resultPanel = document.getElementById('resultPanel');
const commentList = document.getElementById('commentList');

function setVisible(el, visible) {
    el.classList.toggle('hidden', !visible);
}

function showError(message) {
    errorEl.textContent = message;
    setVisible(errorEl, true);
}

function hideError() {
    setVisible(errorEl, false);
}

function setLoading(loadingState) {
    analyzeBtn.disabled = loadingState;
    setVisible(loading, loadingState);
}

function copyText(text) {
    navigator.clipboard.writeText(text).then(() => {
        alert('댓글을 복사했습니다.');
    }).catch((error) => {
        showError('복사 실패: ' + error.message);
    });
}

function renderComments(comments) {
    commentList.innerHTML = '';

    comments.forEach((comment) => {
        const wrapper = document.createElement('article');
        wrapper.className = 'comment-item';
        wrapper.innerHTML = `
            <div>${comment}</div>
            <div class="comment-actions">
                <button class="small-btn" type="button">복사</button>
            </div>
        `;

        wrapper.querySelector('button').addEventListener('click', () => {
            copyText(comment);
        });

        commentList.appendChild(wrapper);
    });
}

async function analyzeAndGenerate() {
    hideError();
    setLoading(true);

    const url = blogUrlInput.value.trim();
    const count = Number(commentCountInput.value || '3');

    if (!url) {
        showError('URL을 입력해주세요.');
        setLoading(false);
        return;
    }

    try {
        const fetchResponse = await fetch(`${API_BASE}/fetch-post-content`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url })
        });
        const fetchData = await fetchResponse.json();

        if (!fetchData.success) {
            showError(fetchData.error || '포스트 추출 실패');
            return;
        }

        const context = fetchData.context || {};
        postTitleEl.textContent = context.post_title || '(제목 없음)';
        postContentEl.textContent = context.post_content || '(본문 없음)';
        setVisible(contextPanel, true);

        const genResponse = await fetch(`${API_BASE}/generate-post-comments`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                post_title: context.post_title,
                post_content: context.post_content,
                count
            })
        });
        const genData = await genResponse.json();

        if (!genData.success) {
            showError(genData.error || '댓글 생성 실패');
            return;
        }

        renderComments(genData.comments || []);
        setVisible(resultPanel, true);
    } catch (error) {
        showError('요청 실패: ' + error.message);
    } finally {
        setLoading(false);
    }
}

analyzeBtn.addEventListener('click', analyzeAndGenerate);
blogUrlInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
        analyzeAndGenerate();
    }
});
