const MAX_REQUEST_BYTES = 20 * 1024 * 1024;
const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024;
const MAX_ATTACHMENTS = 5;
const MAX_TOTAL_ATTACHMENT_BYTES = 15 * 1024 * 1024;
const MAX_COMMUNITY_ARCHIVE_BYTES = 60 * 1024 * 1024;
const MAX_COMMUNITY_REQUEST_BYTES = MAX_COMMUNITY_ARCHIVE_BYTES + 1024 * 1024;
const GITHUB_API = "https://api.github.com";

function jsonResponse(status, payload) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

async function readJsonBody(request, maximumBytes = MAX_REQUEST_BYTES) {
  const declaredLength = Number(request.headers.get("Content-Length") || 0);
  if (declaredLength > maximumBytes) {
    throw new RangeError("The report is too large.");
  }
  if (!request.body) {
    throw new TypeError("A JSON report body is required.");
  }

  const reader = request.body.getReader();
  const chunks = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > maximumBytes) {
      await reader.cancel();
      throw new RangeError("The report is too large.");
    }
    chunks.push(value);
  }

  const body = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return JSON.parse(new TextDecoder().decode(body));
}

function validateReport(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new TypeError("The report must be a JSON object.");
  }
  const title = typeof payload.title === "string" ? payload.title.trim() : "";
  const description =
    typeof payload.description === "string"
      ? payload.description.trim()
      : "";
  if (title.length < 3 || title.length > 160) {
    throw new TypeError("The report title must contain 3 to 160 characters.");
  }
  if (description.length < 5 || description.length > 20000) {
    throw new TypeError(
      "The report description must contain 5 to 20000 characters.",
    );
  }

  const affectedMod =
    typeof payload.affected_mod === "string"
      ? payload.affected_mod.trim().slice(0, 160)
      : "";
  const appVersion =
    typeof payload.app_version === "string"
      ? payload.app_version.trim().slice(0, 80)
      : "unknown";
  const errorContext =
    typeof payload.error_context === "string"
      ? payload.error_context.slice(0, 20000)
      : "";
  const attachments = Array.isArray(payload.attachments)
    ? payload.attachments
    : [];
  if (attachments.length > MAX_ATTACHMENTS) {
    throw new TypeError(`At most ${MAX_ATTACHMENTS} attachments are allowed.`);
  }

  let totalAttachmentBytes = 0;
  const normalizedAttachments = attachments.map((attachment) => {
    if (!attachment || typeof attachment !== "object") {
      throw new TypeError("An attachment has invalid metadata.");
    }
    const filename =
      typeof attachment.filename === "string"
        ? attachment.filename
            .split(/[\\/]/)
            .pop()
            .replace(/[^A-Za-z0-9._-]/g, "_")
            .slice(0, 100)
        : "";
    const contentBase64 = attachment.content_base64;
    if (
      !filename ||
      typeof contentBase64 !== "string" ||
      !/^[A-Za-z0-9+/]*={0,2}$/.test(contentBase64)
    ) {
      throw new TypeError("An attachment has invalid content.");
    }
    let decoded;
    try {
      decoded = atob(contentBase64);
    } catch {
      throw new TypeError("An attachment has invalid Base64 content.");
    }
    const size = decoded.length;
    if (size > MAX_ATTACHMENT_BYTES) {
      throw new TypeError(`${filename} exceeds the 5 MB attachment limit.`);
    }
    totalAttachmentBytes += size;
    if (totalAttachmentBytes > MAX_TOTAL_ATTACHMENT_BYTES) {
      throw new TypeError("Attachments exceed 15 MB in total.");
    }
    return {
      filename,
      content_type:
        typeof attachment.content_type === "string"
          ? attachment.content_type.slice(0, 120)
          : "application/octet-stream",
      content_base64: contentBase64,
    };
  });

  return {
    title,
    description,
    affected_mod: affectedMod,
    app_version: appVersion,
    error_context: errorContext,
    attachments: normalizedAttachments,
  };
}

function validateCommunitySubmission(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new TypeError("The submission metadata must be a JSON object.");
  }
  const mapName =
    typeof payload.map_name === "string" ? payload.map_name.trim() : "";
  const displayName =
    typeof payload.display_name === "string"
      ? payload.display_name.trim()
      : "";
  const author =
    typeof payload.author === "string" ? payload.author.trim() : "";
  const description =
    typeof payload.description === "string"
      ? payload.description.trim()
      : "";
  if (!/^[A-Za-z0-9._-]{1,100}$/.test(mapName)) {
    throw new TypeError("The map ID is invalid.");
  }
  if (!displayName || displayName.length > 80) {
    throw new TypeError("The display name must contain 1 to 80 characters.");
  }
  if (!author || author.length > 80) {
    throw new TypeError("The author must contain 1 to 80 characters.");
  }
  if (!description || description.length > 2000) {
    throw new TypeError("The description must contain 1 to 2000 characters.");
  }
  const modes = Array.isArray(payload.modes)
    ? payload.modes
        .filter((mode) => typeof mode === "string")
        .slice(0, 100)
        .map((mode) => mode.slice(0, 80))
    : [];
  return {
    map_name: mapName,
    display_name: displayName,
    author,
    description,
    modes,
    app_version:
      typeof payload.app_version === "string"
        ? payload.app_version.trim().slice(0, 80)
        : "unknown",
  };
}

function githubHeaders(token) {
  return {
    Accept: "application/vnd.github+json",
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
    "User-Agent": "Cartography-Bug-Reporter",
    "X-GitHub-Api-Version": "2022-11-28",
  };
}

async function createDraftRelease(repository, token, submissionId, submission) {
  const response = await fetch(
    `${GITHUB_API}/repos/${repository}/releases`,
    {
      method: "POST",
      headers: githubHeaders(token),
      body: JSON.stringify({
        tag_name: `community-submission-${submissionId}`,
        name: `[Community review ${submissionId}] ${submission.display_name}`,
        body: "Private, unpublished Community submission awaiting review.",
        draft: true,
        prerelease: true,
      }),
    },
  );
  if (!response.ok) {
    const details = (await response.text()).slice(0, 1000);
    console.error("Could not create private submission archive:", response.status, details);
    throw new Error("Could not create the private submission archive.");
  }
  return response.json();
}

async function uploadCommunityArchive(repository, token, release, archive) {
  if (
    typeof release?.upload_url !== "string" ||
    typeof release?.id !== "number" ||
    typeof archive?.stream !== "function"
  ) {
    throw new Error("The private archive upload is not available.");
  }
  const uploadUrl = release.upload_url.replace(/\{\?.*$/, "");
  const url = new URL(uploadUrl);
  const expectedPath = `/repos/${repository}/releases/${release.id}/assets`;
  if (
    url.origin !== "https://uploads.github.com" ||
    url.pathname !== expectedPath
  ) {
    throw new Error("The private archive upload URL is invalid.");
  }
  url.searchParams.set("name", "community-map.zip");
  const response = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/zip",
      "User-Agent": "Cartography-Community-Submission",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: archive.stream(),
  });
  if (!response.ok) {
    const details = (await response.text()).slice(0, 1000);
    console.error(
      "Could not upload private community package:",
      response.status,
      details,
    );
    throw new Error("Could not store the map package in the private repository.");
  }
  const asset = await response.json();
  if (typeof asset?.browser_download_url !== "string") {
    throw new Error("GitHub did not return a private archive URL.");
  }
  return asset.browser_download_url;
}

async function createIssue(repository, token, issue) {
  const response = await fetch(
    `${GITHUB_API}/repos/${repository}/issues`,
    {
      method: "POST",
      headers: githubHeaders(token),
      body: JSON.stringify(issue),
    },
  );
  if (!response.ok) {
    const details = (await response.text()).slice(0, 1000);
    console.error("Could not create private bug report:", response.status, details);
    throw new Error("Could not create the report in the private GitHub repository.");
  }
  return response.json();
}

function communityIssueBody(submissionId, submission, archiveUrl) {
  return [
    `**Internal submission ID:** \`${submissionId}\``,
    `**Cartography version:** ${submission.app_version || "unknown"}`,
    `**Map ID:** \`${submission.map_name}\``,
    `**Author:** ${submission.author}`,
    `**Display name:** ${submission.display_name}`,
    "",
    "## Description",
    submission.description,
    "",
    "## Game modes",
    submission.modes.length
      ? submission.modes.map((mode) => `- \`${mode}\``).join("\n")
      : "No game modes were reported.",
    "",
    "## Private package",
    `[Download the submitted map package](${archiveUrl})`,
  ].join("\n").slice(0, 60000);
}

async function uploadAttachment(repository, token, reportId, attachment, index) {
  const filename = `${String(index + 1).padStart(2, "0")}-${attachment.filename}`;
  const path = `attachments/${reportId}/${filename}`
    .split("/")
    .map(encodeURIComponent)
    .join("/");
  const response = await fetch(
    `${GITHUB_API}/repos/${repository}/contents/${path}`,
    {
      method: "PUT",
      headers: githubHeaders(token),
      body: JSON.stringify({
        message: `Attach file to Cartography bug report ${reportId}`,
        content: attachment.content_base64,
      }),
    },
  );
  if (!response.ok) {
    const details = (await response.text()).slice(0, 1000);
    console.error(
      "Could not store private bug-report attachment:",
      reportId,
      response.status,
      details,
    );
    throw new Error("Attachment could not be stored in the private repository.");
  }
  const result = await response.json();
  const url = result?.content?.html_url;
  if (typeof url !== "string") {
    throw new Error("GitHub did not return an attachment URL.");
  }
  return url;
}

function issueBody(reportId, report, attachmentLinks, attachmentErrors) {
  const sections = [
    `**Internal report ID:** \`${reportId}\``,
    `**Cartography version:** ${report.app_version || "unknown"}`,
    `**Affected mod:** ${report.affected_mod || "Not provided"}`,
    "",
    "## Description",
    report.description,
  ];
  if (report.error_context) {
    sections.push("", "## Error details", "```text", report.error_context, "```");
  }
  if (attachmentLinks.length) {
    sections.push(
      "",
      "## Attachments",
      ...attachmentLinks.map(({ filename, url }) => `- [${filename}](${url})`),
    );
  }
  if (attachmentErrors.length) {
    sections.push(
      "",
      "## Attachment upload warnings",
      ...attachmentErrors.map((filename) => `- Could not attach: ${filename}`),
    );
  }
  return sections.join("\n").slice(0, 60000);
}

async function updateIssue(repository, token, issueNumber, body) {
  const response = await fetch(
    `${GITHUB_API}/repos/${repository}/issues/${issueNumber}`,
    {
      method: "PATCH",
      headers: githubHeaders(token),
      body: JSON.stringify({ body }),
    },
  );
  if (!response.ok) {
    const details = (await response.text()).slice(0, 1000);
    console.error("Could not update private bug report:", response.status, details);
    throw new Error("Could not update the report with its attachment details.");
  }
}

async function handleReport(request, env) {
  if (!env.REPORT_LIMITER || typeof env.REPORT_LIMITER.limit !== "function") {
    return jsonResponse(503, { error: "Report service is not configured." });
  }
  const ipAddress = request.headers.get("CF-Connecting-IP") || "unknown";
  const rateResult = await env.REPORT_LIMITER.limit({ key: ipAddress });
  if (!rateResult.success) {
    return jsonResponse(429, { error: "Too many reports. Try again later." });
  }
  if (!env.GITHUB_TOKEN) {
    return jsonResponse(503, { error: "Report service is not configured." });
  }
  if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(env.GITHUB_REPOSITORY || "")) {
    return jsonResponse(503, { error: "Report destination is not configured." });
  }

  let report;
  try {
    report = validateReport(await readJsonBody(request));
  } catch (error) {
    const status = error instanceof RangeError ? 413 : 400;
    return jsonResponse(status, { error: error.message });
  }

  const reportId = crypto.randomUUID();
  const issueTitle = `[Bug ${reportId}] ${report.title}`.slice(0, 256);
  const attachmentLinks = [];
  const attachmentErrors = [];
  let issue;
  try {
    issue = await createIssue(env.GITHUB_REPOSITORY, env.GITHUB_TOKEN, {
      title: issueTitle,
      body: issueBody(reportId, report, attachmentLinks, attachmentErrors),
    });
  } catch (error) {
    return jsonResponse(502, { error: error.message });
  }

  for (let index = 0; index < report.attachments.length; index += 1) {
    const attachment = report.attachments[index];
    try {
      const url = await uploadAttachment(
        env.GITHUB_REPOSITORY,
        env.GITHUB_TOKEN,
        reportId,
        attachment,
        index,
      );
      attachmentLinks.push({ filename: attachment.filename, url });
    } catch {
      attachmentErrors.push(attachment.filename);
    }
  }

  try {
    await updateIssue(
      env.GITHUB_REPOSITORY,
      env.GITHUB_TOKEN,
      issue.number,
      issueBody(reportId, report, attachmentLinks, attachmentErrors),
    );
  } catch {
    attachmentErrors.push("Could not update the issue with attachment links.");
  }

  return jsonResponse(201, {
    report_id: reportId,
    attachment_errors: attachmentErrors,
  });
}

async function handleCommunitySubmission(request, env) {
  if (!env.REPORT_LIMITER || typeof env.REPORT_LIMITER.limit !== "function") {
    return jsonResponse(503, { error: "Submission service is not configured." });
  }
  const ipAddress = request.headers.get("CF-Connecting-IP") || "unknown";
  const rateResult = await env.REPORT_LIMITER.limit({ key: ipAddress });
  if (!rateResult.success) {
    return jsonResponse(429, { error: "Too many submissions. Try again later." });
  }
  if (!env.GITHUB_TOKEN) {
    return jsonResponse(503, { error: "Submission service is not configured." });
  }
  if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(env.GITHUB_REPOSITORY || "")) {
    return jsonResponse(503, { error: "Submission destination is not configured." });
  }
  const contentLength = request.headers.get("Content-Length");
  if (contentLength === null || !/^\d+$/.test(contentLength)) {
    return jsonResponse(411, { error: "A content length is required." });
  }
  const declaredLength = Number(contentLength);
  if (
    !Number.isSafeInteger(declaredLength) ||
    declaredLength < 1 ||
    declaredLength > MAX_COMMUNITY_REQUEST_BYTES
  ) {
    return jsonResponse(413, { error: "The map package is too large." });
  }

  let submission;
  let archive;
  try {
    const form = await request.formData();
    const metadata = form.get("metadata");
    archive = form.get("archive");
    if (typeof metadata !== "string" || metadata.length > 32000) {
      throw new TypeError("Submission metadata is missing or too large.");
    }
    submission = validateCommunitySubmission(JSON.parse(metadata));
    if (
      !archive ||
      typeof archive !== "object" ||
      typeof archive.stream !== "function" ||
      typeof archive.size !== "number" ||
      archive.size < 1 ||
      archive.size > MAX_COMMUNITY_ARCHIVE_BYTES ||
      typeof archive.name !== "string" ||
      !archive.name.toLowerCase().endsWith(".zip")
    ) {
      throw new TypeError("A valid ZIP map package is required.");
    }
  } catch (error) {
    const status = error instanceof RangeError ? 413 : 400;
    return jsonResponse(status, { error: error.message });
  }

  const submissionId = crypto.randomUUID();
  let release;
  let archiveUrl;
  try {
    release = await createDraftRelease(
      env.GITHUB_REPOSITORY,
      env.GITHUB_TOKEN,
      submissionId,
      submission,
    );
    archiveUrl = await uploadCommunityArchive(
      env.GITHUB_REPOSITORY,
      env.GITHUB_TOKEN,
      release,
      archive,
    );
  } catch (error) {
    return jsonResponse(502, { error: error.message });
  }

  try {
    await createIssue(env.GITHUB_REPOSITORY, env.GITHUB_TOKEN, {
      title: `[Community review ${submissionId}] ${submission.display_name}`.slice(
        0,
        256,
      ),
      body: communityIssueBody(submissionId, submission, archiveUrl),
    });
  } catch (error) {
    return jsonResponse(502, { error: error.message });
  }

  return jsonResponse(201, {
    submission_id: submissionId,
    attachment_errors: [],
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/report" && url.pathname !== "/community-submission") {
      return jsonResponse(404, { error: "Not found." });
    }
    if (request.method !== "POST") {
      return jsonResponse(405, { error: "Method not allowed." });
    }
    const contentType = request.headers.get("Content-Type") || "";
    try {
      if (url.pathname === "/report") {
        if (!contentType.startsWith("application/json")) {
          return jsonResponse(415, { error: "A JSON request is required." });
        }
        return await handleReport(request, env);
      }
      if (!contentType.startsWith("multipart/form-data; boundary=")) {
        return jsonResponse(415, {
          error: "A multipart map package is required.",
        });
      }
      return await handleCommunitySubmission(request, env);
    } catch (error) {
      console.error("Unexpected private submission service failure:", error);
      return jsonResponse(500, { error: "The request could not be processed." });
    }
  },
};

export { validateCommunitySubmission, validateReport };
