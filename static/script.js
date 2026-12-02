document.addEventListener("DOMContentLoaded", () => {
    const bars = document.querySelector(".bar");
    const close = document.querySelector(".close");
    const menu = document.querySelector(".menu");

    if (bars && menu) {
        bars.addEventListener("click", () => {
            menu.classList.add("active");
            if (typeof gsap !== "undefined") {
                gsap.from(".menu", { opacity: 0, duration: 0.25 });
                gsap.from(".menu ul", { opacity: 0, x: -60, duration: 0.3 });
            }
        });
    }

    if (close && menu) {
        close.addEventListener("click", () => {
            menu.classList.remove("active");
        });
    }

    if (menu) {
        menu.querySelectorAll("a").forEach((link) => {
            link.addEventListener("click", () => menu.classList.remove("active"));
        });
    }

    // Dismissible site alert messages
    document.querySelectorAll(".site-alert-close").forEach((btn) => {
        btn.addEventListener("click", () => {
            const alert = btn.closest(".site-alert");
            if (alert) alert.remove();
        });
    });

    // Optional subtle GSAP entrance animations (uses gsap.from so elements never remain hidden)
    if (typeof gsap !== "undefined" && document.querySelector(".home .content h1")) {
        gsap.from(".home .content h5, .home .content h1, .home .content p, .home .content .search", {
            y: 25,
            opacity: 0,
            duration: 0.55,
            stagger: 0.1,
            ease: "power2.out",
            clearProps: "all",
        });

        if (typeof ScrollTrigger !== "undefined") {
            gsap.registerPlugin(ScrollTrigger);
            [".travel .box", ".destinations .gallery .box", ".featured .gallery .box"].forEach((selector) => {
                const items = document.querySelectorAll(selector);
                if (items.length) {
                    gsap.from(items, {
                        y: 25,
                        opacity: 0,
                        duration: 0.5,
                        stagger: 0.08,
                        clearProps: "all",
                        scrollTrigger: {
                            trigger: items[0],
                            start: "top 90%",
                            once: true,
                        },
                    });
                }
            });
        }
    }
});
