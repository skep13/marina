use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use security_framework::{
    os::macos::keychain::SecKeychain,
    passwords::{delete_generic_password, get_generic_password, set_generic_password},
};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::sync::{Mutex, OnceLock};

const SERVICE: &str = "com.skep13.marina";
const KEY_MISSING: i32 = -25300;
const INTERACTION_REQUIRED: i32 = -25308;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Credential {
    Hermes,
    Voice,
    Guest,
}

impl Credential {
    fn index(self) -> usize {
        match self {
            Self::Hermes => 0,
            Self::Voice => 1,
            Self::Guest => 2,
        }
    }

    fn account(self) -> Result<String, String> {
        // A locally signed release gets a different trusted executable when
        // rebuilt. Match the Keychain item to the actual installed binary.
        // A build signed with a real certificate (build-mac.sh leaves a
        // stable-signing marker) keeps one identity, so its names are fixed.
        static SCOPE: OnceLock<Result<Option<String>, String>> = OnceLock::new();
        let scope = SCOPE.get_or_init(|| {
            let executable = std::env::current_exe().map_err(|error| error.to_string())?;
            let stable = executable
                .parent()
                .and_then(std::path::Path::parent)
                .is_some_and(|contents| contents.join("Resources/stable-signing").is_file());
            if stable {
                return Ok(None);
            }
            let bytes = std::fs::read(executable).map_err(|error| error.to_string())?;
            Ok(Some(URL_SAFE_NO_PAD.encode(Sha256::digest(bytes))))
        });
        let name = match self {
            Self::Hermes => "hermes-api",
            Self::Voice => "marina-voice-api",
            Self::Guest => "guest-hermes-api",
        };
        Ok(match scope.as_ref().map_err(Clone::clone)? {
            Some(hash) => format!("{name}-{hash}"),
            None => name.to_owned(),
        })
    }
}

#[derive(Default)]
pub struct CredentialStore {
    // None means the slot has not been looked up. Serialize Keychain calls so
    // the process-local no-dialog setting is always restored in order.
    cache: Mutex<[Option<Option<String>>; 3]>,
}

fn keychain_error(error: security_framework::base::Error) -> String {
    if error.code() == INTERACTION_REQUIRED {
        "Marina’s Keychain items are unavailable. Unlock the login Keychain and rerun the Marina installer.".into()
    } else {
        format!("Could not access Marina’s Keychain items: {error}")
    }
}

impl CredentialStore {
    pub fn read(&self, credential: Credential) -> Result<Option<String>, String> {
        let mut cache = self
            .cache
            .lock()
            .map_err(|_| "Credential storage is unavailable.")?;
        let slot = &mut cache[credential.index()];
        if let Some(key) = slot {
            return Ok(key.clone());
        }
        let account = credential.account()?;
        let _quiet = SecKeychain::disable_user_interaction().map_err(keychain_error)?;
        let key = match get_generic_password(SERVICE, &account) {
            Ok(bytes) => Some(String::from_utf8(bytes).map_err(|_| "The saved key is invalid.")?),
            Err(error) if error.code() == KEY_MISSING => None,
            Err(error) => return Err(keychain_error(error)),
        };
        *slot = Some(key.clone());
        Ok(key)
    }

    pub fn write(&self, credential: Credential, key: Option<&str>) -> Result<(), String> {
        let mut cache = self
            .cache
            .lock()
            .map_err(|_| "Credential storage is unavailable.")?;
        let account = credential.account()?;
        let _quiet = SecKeychain::disable_user_interaction().map_err(keychain_error)?;
        if let Some(key) = key {
            set_generic_password(SERVICE, &account, key.as_bytes()).map_err(keychain_error)?;
        } else if let Err(error) = delete_generic_password(SERVICE, &account) {
            if error.code() != KEY_MISSING {
                return Err(keychain_error(error));
            }
        }
        cache[credential.index()] = Some(key.map(str::to_owned));
        Ok(())
    }
}

pub fn valid_key(key: &str) -> bool {
    !key.is_empty() && key.len() <= 2048 && key.bytes().all(|byte| byte.is_ascii_graphic())
}
