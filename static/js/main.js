/**
 * ProjectWright - Main JavaScript File
 * Site-wide functionality and utilities
 */

// Global app configuration
const ProjectWright = {
    config: {
        apiBaseUrl: window.location.origin,
        paystackPublicKey: null, // Will be set from backend
        maxRetries: 3,
        retryDelay: 1000,
    },

    // Initialize the application
    init: function () {
        this.setupEventListeners();
        this.initializeComponents();
        this.loadConfiguration();
    },

    // Load configuration from backend
    loadConfiguration: function () {
        // This would typically load from a configuration endpoint
        // For now, we'll set basic defaults
        console.log("ProjectWright initialized");
    },

    // Setup global event listeners
    setupEventListeners: function () {
        // Handle form submissions with loading states
        document.addEventListener(
            "submit",
            this.handleFormSubmission.bind(this),
        );

        // Handle credit purchase buttons
        document.addEventListener(
            "click",
            this.handleCreditPurchase.bind(this),
        );

        // Handle project generation
        document.addEventListener(
            "click",
            this.handleProjectGeneration.bind(this),
        );

        // Handle file downloads
        document.addEventListener("click", this.handleFileDownload.bind(this));

        // Handle copy to clipboard
        document.addEventListener(
            "click",
            this.handleCopyToClipboard.bind(this),
        );
    },

    // Initialize components
    initializeComponents: function () {
        this.initializeTooltips();
        this.initializeModals();
        this.initializeProgressBars();
        this.initializeCopyButtons();
    },
};

// Utility Functions
const Utils = {
    // Show loading spinner
    showLoading: function (element, text = "Loading...") {
        if (element) {
            const originalContent = element.innerHTML;
            element.dataset.originalContent = originalContent;
            element.innerHTML = `
                <i class="fas fa-spinner fa-spin mr-2"></i>
                ${text}
            `;
            element.disabled = true;
            element.classList.add("opacity-75", "cursor-not-allowed");
        }
    },

    // Hide loading spinner
    hideLoading: function (element) {
        if (element && element.dataset.originalContent) {
            element.innerHTML = element.dataset.originalContent;
            element.disabled = false;
            element.classList.remove("opacity-75", "cursor-not-allowed");
            delete element.dataset.originalContent;
        }
    },

    // Show toast notification
    showToast: function (message, type = "info", duration = 5000) {
        const toast = document.createElement("div");
        const bgColor =
            {
                success: "bg-green-500",
                error: "bg-red-500",
                warning: "bg-yellow-500",
                info: "bg-blue-500",
            }[type] || "bg-blue-500";

        const icon =
            {
                success: "fa-check-circle",
                error: "fa-exclamation-circle",
                warning: "fa-exclamation-triangle",
                info: "fa-info-circle",
            }[type] || "fa-info-circle";

        toast.className = `fixed top-4 right-4 ${bgColor} text-white px-6 py-3 rounded-lg shadow-lg z-50 transition-all transform translate-x-full`;
        toast.innerHTML = `
            <div class="flex items-center">
                <i class="fas ${icon} mr-2"></i>
                <span>${message}</span>
                <button onclick="this.parentElement.parentElement.remove()" class="ml-4 text-white hover:text-gray-200">
                    <i class="fas fa-times"></i>
                </button>
            </div>
        `;

        document.body.appendChild(toast);

        // Animate in
        setTimeout(() => {
            toast.classList.remove("translate-x-full");
        }, 100);

        // Auto remove
        setTimeout(() => {
            toast.classList.add("translate-x-full");
            setTimeout(() => {
                if (toast.parentElement) {
                    toast.parentElement.removeChild(toast);
                }
            }, 300);
        }, duration);
    },

    // Format currency
    formatCurrency: function (amount, currency = "GHS") {
        return new Intl.NumberFormat("en-GH", {
            style: "currency",
            currency: currency,
            minimumFractionDigits: 2,
        }).format(amount);
    },

    // Format date
    formatDate: function (dateString) {
        const date = new Date(dateString);
        return date.toLocaleDateString("en-GH", {
            year: "numeric",
            month: "long",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
        });
    },

    // Debounce function
    debounce: function (func, wait, immediate) {
        let timeout;
        return function executedFunction() {
            const context = this;
            const args = arguments;
            const later = function () {
                timeout = null;
                if (!immediate) func.apply(context, args);
            };
            const callNow = immediate && !timeout;
            clearTimeout(timeout);
            timeout = setTimeout(later, wait);
            if (callNow) func.apply(context, args);
        };
    },

    // Copy text to clipboard
    copyToClipboard: function (text) {
        return navigator.clipboard
            .writeText(text)
            .then(() => {
                this.showToast("Copied to clipboard!", "success", 2000);
            })
            .catch(() => {
                // Fallback for older browsers
                const textArea = document.createElement("textarea");
                textArea.value = text;
                document.body.appendChild(textArea);
                textArea.select();
                document.execCommand("copy");
                document.body.removeChild(textArea);
                this.showToast("Copied to clipboard!", "success", 2000);
            });
    },
};

// API Helper Functions
const API = {
    // Make API request
    request: async function (url, options = {}) {
        const defaultOptions = {
            headers: {
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest",
            },
            credentials: "same-origin",
        };

        const config = { ...defaultOptions, ...options };

        try {
            const response = await fetch(url, config);
            const data = await response.json();

            if (!response.ok) {
                throw new Error(
                    data.message || `HTTP error! status: ${response.status}`,
                );
            }

            return data;
        } catch (error) {
            console.error("API request failed:", error);
            throw error;
        }
    },

    // Get user credits
    getUserCredits: async function () {
        return this.request("/api/user/credits");
    },

    // Check project status
    checkProjectStatus: async function (projectId) {
        return this.request(`/api/projects/${projectId}/status`);
    },

    // Get project progress
    getProjectProgress: async function (projectId) {
        return this.request(`/api/projects/${projectId}/progress`);
    },
};

// Payment Processing
const Payment = {
    // Initialize Paystack payment
    initializePayment: function (email, amount, reference, callback) {
        if (typeof PaystackPop === "undefined") {
            Utils.showToast(
                "Payment system not loaded. Please refresh and try again.",
                "error",
            );
            return;
        }

        const handler = PaystackPop.setup({
            key: ProjectWright.config.paystackPublicKey,
            email: email,
            amount: amount * 100, // Convert to kobo
            currency: "GHS",
            ref: reference,
            metadata: {
                custom_fields: [
                    {
                        display_name: "Project Credits",
                        variable_name: "credits",
                        value: Math.floor(amount / 25), // Assuming ₵25 per credit
                    },
                ],
            },
            callback: function (response) {
                callback(response);
            },
            onClose: function () {
                Utils.showToast("Payment cancelled", "warning");
            },
        });

        handler.openIframe();
    },

    // Verify payment
    verifyPayment: async function (reference) {
        try {
            return await API.request("/payments/verify", {
                method: "POST",
                body: JSON.stringify({ reference: reference }),
            });
        } catch (error) {
            Utils.showToast("Payment verification failed", "error");
            throw error;
        }
    },
};

// Project Generation Functions
const ProjectGenerator = {
    // Start project generation
    startGeneration: async function (formData, progressCallback) {
        try {
            const response = await API.request("/projects/generate", {
                method: "POST",
                body: JSON.stringify(formData),
            });

            if (response.project_id) {
                this.monitorProgress(response.project_id, progressCallback);
            }

            return response;
        } catch (error) {
            Utils.showToast("Failed to start project generation", "error");
            throw error;
        }
    },

    // Monitor generation progress
    monitorProgress: function (projectId, callback) {
        const checkProgress = async () => {
            try {
                const progress = await API.getProjectProgress(projectId);

                if (callback) {
                    callback(progress);
                }

                if (progress.status === "completed") {
                    Utils.showToast("Project generation completed!", "success");
                    return;
                } else if (progress.status === "failed") {
                    Utils.showToast(
                        "Project generation failed. Please try again.",
                        "error",
                    );
                    return;
                }

                // Continue monitoring if still in progress
                if (progress.status === "generating") {
                    setTimeout(checkProgress, 2000);
                }
            } catch (error) {
                console.error("Error checking progress:", error);
            }
        };

        checkProgress();
    },

    // Update progress bar
    updateProgressBar: function (percentage, message = "") {
        const progressBar = document.getElementById("generation-progress");
        const progressText = document.getElementById("progress-text");

        if (progressBar) {
            progressBar.style.width = `${percentage}%`;
            progressBar.setAttribute("aria-valuenow", percentage);
        }

        if (progressText) {
            progressText.textContent = message || `${percentage}% complete`;
        }
    },
};

// Event Handlers
ProjectWright.handleFormSubmission = function (e) {
    const form = e.target;

    // Only handle forms with data-loading attribute
    if (!form.hasAttribute("data-loading")) return;

    const submitButton = form.querySelector('button[type="submit"]');
    if (submitButton) {
        Utils.showLoading(submitButton, "Processing...");

        // Re-enable button after form submission completes
        setTimeout(() => {
            Utils.hideLoading(submitButton);
        }, 10000); // Fallback timeout
    }
};

ProjectWright.handleCreditPurchase = function (e) {
    if (!e.target.hasAttribute("data-buy-credits")) return;

    e.preventDefault();
    const button = e.target;
    const amount = button.dataset.amount;
    const userEmail = button.dataset.email;
    const reference = "txn_" + Math.random().toString(36).substr(2, 9);

    Payment.initializePayment(
        userEmail,
        amount,
        reference,
        async (response) => {
            Utils.showLoading(button, "Verifying...");

            try {
                const verification = await Payment.verifyPayment(
                    response.reference,
                );
                if (verification.success) {
                    Utils.showToast(
                        "Payment successful! Credits added to your account.",
                        "success",
                    );
                    setTimeout(() => {
                        window.location.reload();
                    }, 2000);
                }
            } catch (error) {
                Utils.showToast(
                    "Payment verification failed. Please contact support.",
                    "error",
                );
            } finally {
                Utils.hideLoading(button);
            }
        },
    );
};

ProjectWright.handleProjectGeneration = function (e) {
    if (!e.target.hasAttribute("data-generate-project")) return;

    e.preventDefault();
    const button = e.target;
    const form = button.closest("form");

    if (!form) return;

    const formData = new FormData(form);
    const projectData = Object.fromEntries(formData.entries());

    Utils.showLoading(button, "Starting generation...");

    ProjectGenerator.startGeneration(projectData, (progress) => {
        ProjectGenerator.updateProgressBar(
            progress.percentage,
            progress.message,
        );
    })
        .then((response) => {
            if (response.success) {
                Utils.showToast(
                    "Project generation started successfully!",
                    "success",
                );
            }
        })
        .catch((error) => {
            Utils.showToast("Failed to start project generation", "error");
        })
        .finally(() => {
            Utils.hideLoading(button);
        });
};

ProjectWright.handleFileDownload = function (e) {
    if (!e.target.hasAttribute("data-download")) return;

    e.preventDefault();
    const button = e.target;
    const downloadUrl = button.getAttribute("href") || button.dataset.url;

    Utils.showLoading(button, "Downloading...");

    // Create a temporary link and click it
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = "";
    link.target = "_blank";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    setTimeout(() => {
        Utils.hideLoading(button);
    }, 2000);
};

ProjectWright.handleCopyToClipboard = function (e) {
    if (!e.target.hasAttribute("data-copy")) return;

    e.preventDefault();
    const button = e.target;
    const textToCopy = button.dataset.copy;

    Utils.copyToClipboard(textToCopy);
};

// Component Initializers
ProjectWright.initializeTooltips = function () {
    // Initialize tooltips for elements with data-tooltip attribute
    document.querySelectorAll("[data-tooltip]").forEach((element) => {
        element.addEventListener("mouseenter", function () {
            const tooltip = document.createElement("div");
            tooltip.className =
                "absolute z-50 px-2 py-1 text-sm text-white bg-gray-900 rounded shadow-lg tooltip";
            tooltip.textContent = this.dataset.tooltip;

            document.body.appendChild(tooltip);

            const rect = this.getBoundingClientRect();
            tooltip.style.top = rect.top - tooltip.offsetHeight - 5 + "px";
            tooltip.style.left =
                rect.left + (rect.width - tooltip.offsetWidth) / 2 + "px";
        });

        element.addEventListener("mouseleave", function () {
            const tooltip = document.querySelector(".tooltip");
            if (tooltip) {
                tooltip.remove();
            }
        });
    });
};

ProjectWright.initializeModals = function () {
    // Modal functionality will be handled by Alpine.js
    // This is just a placeholder for any additional modal logic
};

ProjectWright.initializeProgressBars = function () {
    // Animate progress bars on page load
    document.querySelectorAll(".progress-bar").forEach((bar) => {
        const targetWidth = bar.dataset.progress || "0";
        setTimeout(() => {
            bar.style.width = targetWidth + "%";
        }, 500);
    });
};

ProjectWright.initializeCopyButtons = function () {
    // Add copy functionality to code blocks and other copyable content
    document.querySelectorAll(".copyable").forEach((element) => {
        const copyBtn = document.createElement("button");
        copyBtn.innerHTML = '<i class="fas fa-copy"></i>';
        copyBtn.className =
            "copy-btn absolute top-2 right-2 p-2 bg-gray-700 text-white rounded hover:bg-gray-600";
        copyBtn.onclick = () => Utils.copyToClipboard(element.textContent);

        element.style.position = "relative";
        element.appendChild(copyBtn);
    });
};

// Auto-refresh credits display
const CreditManager = {
    refreshInterval: null,

    startAutoRefresh: function () {
        this.refreshInterval = setInterval(
            this.updateCreditsDisplay.bind(this),
            30000,
        ); // Every 30 seconds
    },

    stopAutoRefresh: function () {
        if (this.refreshInterval) {
            clearInterval(this.refreshInterval);
        }
    },

    updateCreditsDisplay: async function () {
        try {
            const credits = await API.getUserCredits();
            const creditElements = document.querySelectorAll("[data-credits]");

            creditElements.forEach((element) => {
                element.textContent = `${credits.balance} credits`;
            });
        } catch (error) {
            console.error("Failed to update credits display:", error);
        }
    },
};

// Form Validation
const FormValidator = {
    validateEmail: function (email) {
        const re = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/;
        return re.test(email);
    },

    validateRequired: function (value) {
        return value.trim().length > 0;
    },

    validateMinLength: function (value, minLength) {
        return value.length >= minLength;
    },

    validateForm: function (form) {
        let isValid = true;
        const errors = [];

        // Check required fields
        form.querySelectorAll("[required]").forEach((field) => {
            if (!this.validateRequired(field.value)) {
                isValid = false;
                errors.push(`${field.name || field.id} is required`);
                field.classList.add("border-red-500");
            } else {
                field.classList.remove("border-red-500");
            }
        });

        // Check email fields
        form.querySelectorAll('input[type="email"]').forEach((field) => {
            if (field.value && !this.validateEmail(field.value)) {
                isValid = false;
                errors.push("Please enter a valid email address");
                field.classList.add("border-red-500");
            } else {
                field.classList.remove("border-red-500");
            }
        });

        return { isValid, errors };
    },
};

// Initialize when DOM is loaded
document.addEventListener("DOMContentLoaded", function () {
    ProjectWright.init();
    CreditManager.startAutoRefresh();
});

// Cleanup when page is unloaded
window.addEventListener("beforeunload", function () {
    CreditManager.stopAutoRefresh();
});

// Export for global access
window.ProjectWright = ProjectWright;
window.Utils = Utils;
window.API = API;
window.Payment = Payment;
window.ProjectGenerator = ProjectGenerator;
window.FormValidator = FormValidator;
