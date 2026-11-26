(function () {
    const key = `client-synced-${document.currentScript.dataset.userId}`;
    const url = new URL(location.href);
    if (url.searchParams.has("sync")) {
        sessionStorage.setItem(key, "1");
        url.searchParams.delete("sync");
        history.replaceState(null, "", url);
    } else if (!sessionStorage.getItem(key)) {
        url.searchParams.set("sync", "1");
        location.replace(url);
    }
})();
