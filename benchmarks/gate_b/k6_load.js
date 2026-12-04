import http from "k6/http";

export const options = {
  vus: 60,
  duration: "90s",
};

export default function () {
  http.get("http://gateb-fastapi:8000/pbkdf2");
}
