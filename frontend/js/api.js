/**
 * Crochet Pattern Studio — REST & SSE API Client
 * Exposed cleanly on window.StudioAPI (zero build step, works 100% offline).
 */
(function (global) {
  "use strict";

  const BASE = "";

  async function requestJSON(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }

    let response;
    try {
      response = await fetch(BASE + path, opts);
    } catch (networkErr) {
      throw new Error("无法连接到打版服务，请确认后端服务已启动 (" + networkErr.message + ")");
    }

    const contentType = response.headers.get("content-type") || "";
    const isJson = contentType.includes("application/json");
    const payload = isJson ? await response.json() : await response.text();

    if (!response.ok) {
      let msg = "请求失败 (HTTP " + response.status + ")";
      if (isJson && payload) {
        if (typeof payload.detail === "string") {
          msg = payload.detail;
        } else if (Array.isArray(payload.detail)) {
          msg = payload.detail
            .map(function (d) {
              const loc = Array.isArray(d.loc) ? d.loc.join(".") : "";
              return (loc ? loc + ": " : "") + (d.msg || JSON.stringify(d));
            })
            .join("；");
        }
      } else if (typeof payload === "string" && payload.trim()) {
        msg = payload.slice(0, 200);
      }
      const err = new Error(msg);
      err.status = response.status;
      err.payload = payload;
      throw err;
    }

    return payload;
  }

  function buildQuery(params) {
    const usp = new URLSearchParams();
    Object.keys(params || {}).forEach(function (k) {
      const v = params[k];
      if (v !== undefined && v !== null && v !== "") {
        usp.set(k, String(v));
      }
    });
    const qs = usp.toString();
    return qs ? "?" + qs : "";
  }

  const StudioAPI = {
    getHealth: function () {
      return requestJSON("/api/health");
    },

    listKnowledge: function (params) {
      const query = buildQuery(params || {});
      return requestJSON("/api/knowledge" + query);
    },

    listOrders: function () {
      return requestJSON("/api/orders");
    },

    createOrder: function (payload) {
      return requestJSON("/api/orders", {
        method: "POST",
        body: payload,
      });
    },

    importBlueprint: function (payload) {
      return requestJSON("/api/orders/import-blueprint", {
        method: "POST",
        body: payload,
      });
    },

    exportBlueprint: function (orderId) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/blueprint");
    },

    updateRound: function (orderId, partId, roundNum, payload) {
      return requestJSON(
        "/api/orders/" +
          encodeURIComponent(orderId) +
          "/parts/" +
          encodeURIComponent(partId) +
          "/rounds/" +
          encodeURIComponent(roundNum),
        {
          method: "PATCH",
          body: payload,
        }
      );
    },

    getOrder: function (orderId) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId));
    },

    deleteOrder: function (orderId) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId), {
        method: "DELETE",
      });
    },

    uploadImage: function (orderId, file) {
      const fd = new FormData();
      fd.append("file", file);
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/upload-image", {
        method: "POST",
        body: fd,
      });
    },

    submitGate1: function (orderId, payload) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/gate1", {
        method: "POST",
        body: payload,
      });
    },

    submitGate2: function (orderId, payload) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/gate2", {
        method: "POST",
        body: payload,
      });
    },

    submitFeedback: function (orderId, payload) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/feedback", {
        method: "POST",
        body: payload,
      });
    },

    verifyOrder: function (orderId, saveToKbPartIds) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/verify", {
        method: "POST",
        body: {
          save_to_kb_part_ids: Array.isArray(saveToKbPartIds) ? saveToKbPartIds : [],
        },
      });
    },

    promoteToKnowledge: function (orderId, partIds, notes) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/knowledge/promote", {
        method: "POST",
        body: {
          part_ids: Array.isArray(partIds) ? partIds : [partIds],
          notes: notes || "",
        },
      });
    },

    getPreview3D: function (orderId) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/preview3d");
    },

    listSnapshots: function (orderId) {
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/snapshots");
    },

    diffSnapshots: function (orderId, fromId, toId) {
      const query = buildQuery({ from_id: fromId, to_id: toId });
      return requestJSON("/api/orders/" + encodeURIComponent(orderId) + "/diff" + query);
    },

    getExportUrl: function (orderId, edition, fmt, download) {
      const query = buildQuery({
        edition: edition || "delivery",
        fmt: fmt || "html",
        download: download ? "true" : "false",
      });
      return BASE + "/api/orders/" + encodeURIComponent(orderId) + "/export" + query;
    },

    subscribeEvents: function (orderId, onMessage, onError) {
      if (typeof EventSource === "undefined") {
        return null;
      }
      const es = new EventSource(BASE + "/api/orders/" + encodeURIComponent(orderId) + "/events");
      es.onmessage = function (evt) {
        try {
          const data = JSON.parse(evt.data);
          if (typeof onMessage === "function") onMessage(data);
        } catch (_err) {
          // Ignore keep-alive or malformed comments
        }
      };
      es.onerror = function (err) {
        if (typeof onError === "function") onError(err);
      };
      return es;
    },
  };

  global.StudioAPI = StudioAPI;
})(window);
