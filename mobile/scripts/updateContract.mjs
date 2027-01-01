/**
 * Montagem do espelho do contrato de atualização.
 *
 * Usado pelos dois scripts que escrevem o espelho:
 *   - `sync-version.mjs`  → identidade (versão/piso/canal/runtime);
 *   - `generate-manifest.mjs --mirror` → identidade + integridade do APK
 *     (SHA-256/tamanho), depois que o APK da run está compilado.
 *
 * Um único lugar decide o formato, então a raiz do repositório e o arquivo
 * embutido no backend nunca ganham campos diferentes.
 */

export const APPLICATION_ID = "com.gasflowdriver";
export const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * O APK do Driver vive no store próprio do GasFlow:
 * `/updates/releases/{stable|beta}/GasFlowDriver-{versão}.apk`.
 * Ao mudar a versão, o espelho legado deve apontar para o novo arquivo em
 * vez de manter o nome antigo.
 */
export function retargetDownloadUrl(value, versionName) {
  if (typeof value !== "string" || !/\.apk$/i.test(value)) return value;
  return value.replace(
    /(\/updates\/releases\/(?:stable|beta)\/)GasFlowDriver-[^/]*\.apk$/i,
    `$1GasFlowDriver-${versionName}.apk`,
  );
}

export function renderMirror(version, previous, options = {}) {
  const { applicationId = true, apk = null, changelog = null, downloadUrl: downloadUrlOverride = null, releaseDate: releaseDateOverride = null } = options;
  const sameRelease =
    previous !== null &&
    previous.latest_version === version.versionName &&
    Number(previous.version_code) === version.versionCode;

  const editor = previous ?? {};
  const downloadUrl = retargetDownloadUrl(
    typeof downloadUrlOverride === "string" && downloadUrlOverride.trim().length > 0
      ? downloadUrlOverride.trim()
      : typeof editor.download_url === "string"
        ? editor.download_url
        : "",
    version.versionName,
  );
  const changelogText =
    typeof changelog === "string" && changelog.trim().length > 0
      ? changelog.trim()
      : typeof editor.changelog === "string" && editor.changelog.trim().length > 0
        ? editor.changelog.trim()
        : `Atualização ${version.versionName} do GasFlow Entregador.`;
  const releaseDate =
    typeof releaseDateOverride === "string" && ISO_DATE.test(releaseDateOverride)
      ? releaseDateOverride
      : sameRelease &&
          typeof editor.release_date === "string" &&
          ISO_DATE.test(editor.release_date)
        ? editor.release_date
        : new Date().toISOString().slice(0, 10);

  const mirror = {
    schema_version: 1,
    ...(applicationId ? { application_id: APPLICATION_ID } : {}),
    latest_version: version.versionName,
    version_code: version.versionCode,
    min_required: version.minimumSupportedVersionName,
    minimum_supported_version_code: version.minimumSupportedVersionCode,
    channel: version.releaseChannel,
    runtime_version: version.runtimeVersion,
    download_url: downloadUrl,
    changelog: changelogText,
    release_date: releaseDate,
    mandatory: sameRelease ? Boolean(editor.mandatory) : false,
    apk_sha256: apk?.sha256 ?? (sameRelease && typeof editor.apk_sha256 === "string" ? editor.apk_sha256 : null),
    apk_size_bytes: apk?.size ?? (sameRelease && Number.isInteger(editor.apk_size_bytes) ? editor.apk_size_bytes : null),
  };
  return `${JSON.stringify(mirror, null, 2)}\n`;
}
