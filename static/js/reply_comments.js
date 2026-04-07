const API_BASE = '/api';

const blogUrlInput = document.getElementById('blogUrl');
const crawlButton = document.getElementById('crawlButton');
const reloadButton = document.getElementById('reloadButton');
const resetButton = document.getElementById('resetButton');
const generateAllButton = document.getElementById('generateAllButton');
const controls = document.getElementById('controls');
const loading = document.getElementById('loading');
const errorMessage = document.getElementById('errorMessage');
const commentsWrapper = document.getElementById('commentsWrapper');
const commentsContainer = document.getElementById('commentsContainer');
const commentCount = document.getElementById('commentCount');
const toast = document.getElementById('toast');

function setVisible(element, visible) {
    element.classList.toggle('hidden', !visible);
}

function showError(message) {
    errorMessage.textContent = message;
    setVisible(errorMessage, true);
}

function hideError() {
    setVisible(errorMessage, false);
}

function showLoading(show, text) {
    if (text) {
        loading.textContent = text;
    }
    setVisible(loading, show);
    if (show) {
        setVisible(commentsWrapper, false);
    }
}

function showToast(message) {
    toast.textContent = message;
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 1800);
}

function escapeHtml(str) {
    return (str || '').replace(/[&<>'"]/g, (c) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        "'": '&#39;',
        '"': '&quot;'
    }[c]));
}

function copyToClipboard(text) {
    navigator.clipboard.writeText(text || '').then(() => {
        showToast('복사되었습니다');
    }).catch((error) => {
        showError('복사 실패: ' + error.message);
    });
}

async function generateReply(index, commentContent, commenterName, button) {
    button.disabled = true;

    try {
        const response = await fetch(`${API_BASE}/generate-reply`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content: commentContent, writer: commenterName })
        });
        const data = await response.json();

        if (!data.success) {
            showError(data.error || '답글 생성 실패');
            return;
        }

        const replyText = document.getElementById(`reply-${index}`);
        replyText.textContent = data.reply;
        replyText.classList.remove('empty');
        showToast('답글 생성 완료');
    } catch (error) {
        showError('요청 실패: ' + error.message);
    } finally {
        button.disabled = false;
    }
}

function buildRepliesHtml(replies) {
    if (!replies || !replies.length) {
        return '';
    }

    const items = replies.map((reply) => `
        <div class="reply-item">
            <strong>${escapeHtml(reply.writer)}</strong>
            <div>${escapeHtml(reply.content)}</div>
        </div>
    `).join('');

    return `<div class="reply-list">${items}</div>`;
}

function renderComments(comments) {
    commentCount.textContent = String(comments.length);

    commentsContainer.innerHTML = comments.map((comment, index) => `
        <article class="comment-card">
            <div class="comment-head">
                <strong>${escapeHtml(comment.writer)}</strong>
                <span>${escapeHtml(comment.date)}</span>
            </div>
            <div class="comment-body">${escapeHtml(comment.content)}</div>
            ${buildRepliesHtml(comment.replies)}
            <div class="ai-box">
                <div>추천 답글</div>
                <div class="ai-reply-text empty" id="reply-${index}">아직 생성되지 않음</div>
                <div class="btn-row">
                    <button type="button" data-copy="${index}">복사</button>
                    <button type="button" data-generate="${index}">재생성</button>
                </div>
            </div>
        </article>
    `).join('');

    comments.forEach((comment, index) => {
        const copyBtn = commentsContainer.querySelector(`button[data-copy='${index}']`);
        const genBtn = commentsContainer.querySelector(`button[data-generate='${index}']`);

        copyBtn.addEventListener('click', () => {
            const text = document.getElementById(`reply-${index}`).textContent;
            copyToClipboard(text);
        });

        genBtn.addEventListener('click', () => {
            generateReply(index, comment.content, comment.writer, genBtn);
        });
    });
}

async function loadComments() {
    hideError();
    showLoading(true, '댓글 데이터 로드 중입니다...');

    try {
        const response = await fetch(`${API_BASE}/comments`);
        const data = await response.json();

        if (!data.success) {
            showError(data.error || '댓글 로드 실패');
            return;
        }

        const comments = data.comments || [];
        if (!comments.length) {
            showError('답글이 필요한 댓글이 없습니다.');
            return;
        }

        renderComments(comments);
        setVisible(commentsWrapper, true);
    } catch (error) {
        showError('요청 실패: ' + error.message);
    } finally {
        showLoading(false);
    }
}

async function crawlBlog() {
    const blogUrl = blogUrlInput.value.trim();
    if (!blogUrl) {
        showError('URL을 입력해주세요.');
        return;
    }

    hideError();
    showLoading(true, '크롤링 및 분석 중입니다... (1~2분)');
    crawlButton.disabled = true;

    try {
        const response = await fetch(`${API_BASE}/crawl`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: blogUrl })
        });
        const data = await response.json();

        if (!data.success) {
            showError(data.error || '크롤링 실패');
            return;
        }

        setVisible(controls, true);
        showToast(data.message || '수집 완료');
        await loadComments();
    } catch (error) {
        showError('요청 실패: ' + error.message);
    } finally {
        crawlButton.disabled = false;
        showLoading(false);
    }
}

async function generateAllReplies() {
    generateAllButton.disabled = true;
    hideError();

    try {
        const source = await fetch(`${API_BASE}/comments`);
        const sourceData = await source.json();
        const comments = sourceData.comments || [];

        if (!comments.length) {
            showError('댓글이 없습니다.');
            return;
        }

        const response = await fetch(`${API_BASE}/generate-all-replies`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ comments })
        });
        const data = await response.json();

        if (!data.success) {
            showError(data.error || '일괄 생성 실패');
            return;
        }

        Object.entries(data.replies || {}).forEach(([index, text]) => {
            const target = document.getElementById(`reply-${index}`);
            if (target) {
                target.textContent = text;
                target.classList.remove('empty');
            }
        });

        showToast('일괄 생성 완료');
    } catch (error) {
        showError('요청 실패: ' + error.message);
    } finally {
        generateAllButton.disabled = false;
    }
}

function resetPage() {
    blogUrlInput.value = '';
    setVisible(controls, false);
    setVisible(commentsWrapper, false);
    hideError();
}

crawlButton.addEventListener('click', crawlBlog);
reloadButton.addEventListener('click', loadComments);
resetButton.addEventListener('click', resetPage);
generateAllButton.addEventListener('click', generateAllReplies);
blogUrlInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
        crawlBlog();
    }
});
