let lastStatus = "";
let waitingForResponse = false;

/* === Remove background on mobile before page render === */
document.addEventListener("DOMContentLoaded", () => {
    if (window.innerWidth <= 800) {
        document.body.style.background = "none";
        document.body.style.backgroundColor = "#ffffff";
        console.log("Mobile detected → background removed completely");
    }
});

/* === Live status updates === */
async function subscribeStatus() {
    const evtSource = new EventSource("/status/stream");

    evtSource.onmessage = (event) => {
        const { active, waiting, max } = JSON.parse(event.data);
        const newStatus =
            waiting > 0
                ? `In queue: ${waiting} | Active: ${active} / ${max}`
                : `Available | Active: ${active} / ${max}`;

        if (newStatus !== lastStatus) {
            const statusEl = document.getElementById("status");
            statusEl.innerText = newStatus;
            statusEl.style.color = waiting > 0 ? "darkorange" : "green";
            lastStatus = newStatus;
        }
    };

    evtSource.onerror = (err) => {
        document.getElementById("status").innerText = "Connection lost";
        console.error("Status stream error:", err);
    };
}

/* === Handle question submission === */
async function askQuestion() {
    if (waitingForResponse) {
        document.getElementById("notification").innerText =
            "You already submitted a question. Please wait for the response.";
        return;
    }

    const question = document.getElementById("question").value.trim();
    if (!question) return;

    waitingForResponse = true;
    document.getElementById("notification").innerText =
        "You submitted 1 question to the AI Advisor. Please wait for the answer...";

    try {
        const response = await fetch("/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question })
        });

        if (!response.ok) {
            document.getElementById("answer").innerText = "Error: " + response.status;
            return;
        }

        const data = await response.json();
        document.getElementById("answer").innerText = data.answer;

        let sourcesHTML = "<strong>Sources:</strong><ul>";
        data.sources.forEach((src) => {
            const rawDoc = src.document.trim();
            const actualPage = src.page;
            const viewerLink = `/pdfjs/viewer.html?file=/pdf_proxy/${encodeURIComponent(rawDoc)}#page=${actualPage}`;

            let displayPage = actualPage;
            if (rawDoc === "Financial Programming and Policies Volume I Eng.pdf") {
                displayPage = Math.max(actualPage - 7, 1);
            }

            sourcesHTML += `<li>
                <b><a href="${viewerLink}" target="_blank" class="pdf-link">
                    ${src.document}
                </a></b>, page ${displayPage}<br>
                <i>${src.quote}</i>
            </li>`;
        });
        sourcesHTML += "</ul>";

        document.getElementById("sources").innerHTML = sourcesHTML;
    } catch (err) {
        console.error("Ask error:", err);
        document.getElementById("answer").innerText = "Failed to get answer.";
    } finally {
        waitingForResponse = false;
        document.getElementById("notification").innerText = "";
    }
}

/* === QR and status init === */
window.onload = function () {
    const currentUrl = window.location.origin;

    QRCode.toString(currentUrl, { type: 'svg' }, function (err, svg) {
        if (err) {
            console.error("QR Code error:", err);
            return;
        }
        document.getElementById("qrcode").innerHTML = svg;
    });

    subscribeStatus();
};
