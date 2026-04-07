const usageAttempts = document.getElementById('usageAttempts');
const usageRemaining = document.getElementById('usageRemaining');
const usageLimit = document.getElementById('usageLimit');
const usageMeta = document.getElementById('usageMeta');

document.querySelectorAll('.feature-card').forEach((card) => {
    card.addEventListener('mouseenter', () => {
        card.style.transitionDuration = '250ms';
    });
});

async function loadGeminiUsage() {
    try {
        const response = await fetch('/api/gemini-usage');
        const data = await response.json();

        if (!data.success) {
            usageMeta.textContent = '사용량을 불러오지 못했습니다.';
            return;
        }

        const usage = data.usage || {};
        usageAttempts.textContent = String(usage.attempts ?? 0);
        usageRemaining.textContent = String(usage.remaining ?? 0);
        usageLimit.textContent = String(usage.daily_limit ?? 20);

        const lastStatus = usage.last_status ? `마지막 요청: ${usage.last_status}` : '아직 오늘 요청 기록이 없습니다.';
        usageMeta.textContent = `${usage.model || 'gemini'} · ${lastStatus}`;
    } catch (error) {
        usageMeta.textContent = '사용량 조회 실패: ' + error.message;
    }
}

loadGeminiUsage();
setInterval(loadGeminiUsage, 5000);
