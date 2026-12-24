FROM nginxinc/nginx-unprivileged:1.31.7-alpine

# Pull in Alpine security fixes released after the base image was built
# hadolint ignore=DL3066
USER root
# The base image pins nginx and its unused modules to its own build; drop the modules and
# unpin nginx so Alpine's security fixes (nginx, openssl, libxml2, ...) apply
# hadolint ignore=DL3018
RUN apk del --no-cache nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt \
    && apk add --no-cache --upgrade nginx \
    && apk upgrade --no-cache

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/security-headers.conf /etc/nginx/security-headers.conf

WORKDIR /usr/share/nginx/html
COPY index.html picker.css picker.js export_ui.js live_ui.js apply_ui.js cosmetics.js chat_logic.js chat.js app3d.js object_link_child.glb object_link_boy.glb object_link_child_3ds.glb object_link_boy_3ds.glb object_link_child_remake.glb object_link_boy_remake.glb ./
COPY vendor/ ./vendor/

USER 101
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD ["wget", "-q", "--spider", "http://127.0.0.1:8080/"]
